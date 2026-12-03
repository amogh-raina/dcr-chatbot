#!/usr/bin/env python3
"""Apply and verify one EC2 release, restoring the previous set on failure."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path('/opt/dcr-pilot')
REGION = 'eu-north-1'
PROJECT = 'dcr-pilot'
GATEWAY_BIND = '0.0.0.0:80'
HEALTH_BASE = 'http://127.0.0.1'
ROLES = ('app', 'retrieval')
IMAGES = (*ROLES, 'gateway')
SECRET = 'DCR_RUNTIME_CONFIG_JSON'
REQUIRED = {
    'app': {'API_KEY', 'OPENROUTER_API_KEY', 'FAQ_API_KEY', 'DCR_GRAPH_ID',
            'DEMO_USERNAME', 'DEMO_PASSWORD_HASH'},
    'retrieval': {'OPENROUTER_API_KEY', 'FAQ_API_KEY'},
}
SHA = re.compile(r'[a-f0-9]{64}')
COMMIT = re.compile(r'[a-f0-9]{40}')
S3 = re.compile(r's3://[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]/[A-Za-z0-9._/-]+')
IMAGE = re.compile(r'[0-9]{12}\.dkr\.ecr\.eu-north-1\.amazonaws\.com/[a-z0-9._/-]+@sha256:[a-f0-9]{64}')
PARAMETER_NAME = re.compile(r'/[A-Za-z][A-Za-z0-9-]{0,127}/runtime/(app|retrieval)')
VERSION = re.compile(r'[1-9][0-9]{0,10}')


def command(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def file_hash(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def download(uri, destination, expected):
    if not S3.fullmatch(uri) or not SHA.fullmatch(expected):
        raise ValueError('Invalid release artifact reference.')
    command('aws', 's3', 'cp', uri, str(destination), '--region', REGION, '--only-show-errors')
    if file_hash(destination) != expected:
        raise ValueError('Release artifact checksum mismatch.')


def parameter_selector(name, version, role):
    match = PARAMETER_NAME.fullmatch(name)
    if not match or match.group(1) != role or not VERSION.fullmatch(str(version)):
        raise ValueError(f'{role} requires a named runtime parameter and its exact version.')
    return name + ':' + str(version)


def runtime_values(parameters):
    selectors = {role: parameter_selector(**parameters[role], role=role) for role in ROLES}
    result = command('aws', 'ssm', 'get-parameters', '--names', *selectors.values(),
                     '--with-decryption', '--region', REGION, '--output', 'json', '--no-cli-pager',
                     capture_output=True, text=True)
    values = {}
    try:
        data = json.loads(result.stdout)
        response = {entry['Name']: entry for entry in data['Parameters']}
        for role, selector in selectors.items():
            name, version = selector.rsplit(':', 1)
            entry = response[name]
            if entry['Type'] != 'SecureString' or entry['Version'] != int(version):
                raise ValueError
            payload = json.loads(entry['Value'])
            required = REQUIRED[role]
            allowed = required | ({'TOKEN'} if role == 'app' else set())
            if (not isinstance(payload, dict) or not required <= payload.keys() <= allowed
                    or any(not isinstance(value, str) or not value.strip() and name != 'TOKEN'
                           for name, value in payload.items())):
                raise ValueError
            values[role] = payload
        if values['app']['FAQ_API_KEY'] != values['retrieval']['FAQ_API_KEY']:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise ValueError('Runtime parameters must match the service credential schemas, selected versions and FAQ key.') from None
    return values


def check_manifest(manifest, uri):
    prefix = uri.rsplit('/', 1)[0]
    images = manifest['images']
    compose = manifest['compose']
    bundle = manifest['bundle']
    bucket = uri.split('/')[2]
    if (manifest['version'] != 2 or not COMMIT.fullmatch(manifest['commit'])
            or set(images) != set(IMAGES) or any(not IMAGE.fullmatch(image) for image in images.values())
            or len({image.split('@')[0] for image in images.values()}) != 1
            or compose['uri'] != f'{prefix}/docker-compose.yml' or not SHA.fullmatch(compose['sha256'])
            or not S3.fullmatch(bundle['uri']) or not bundle['uri'].startswith(f's3://{bucket}/bundles/')
            or not SHA.fullmatch(bundle['sha256']) or not SHA.fullmatch(bundle['manifest_sha256'])
            or set(manifest['parameters']) != set(ROLES)):
        raise ValueError('Invalid release manifest.')
    for role in ROLES:
        parameter_selector(**manifest['parameters'][role], role=role)


def compose(release, *args, docker_config=None):
    env = {**os.environ, **read_json(release / 'compose-env.json')}
    if docker_config is not None:
        env['DOCKER_CONFIG'] = str(docker_config)
    command('docker', 'compose', '--env-file', '/dev/null', '--project-name', PROJECT,
            '-f', str(release / 'docker-compose.yml'), *args, env=env)


def http(path, headers=None):
    try:
        with urlopen(Request(HEALTH_BASE + path, headers=headers or {}), timeout=3) as response:
            return response.status, response.read(8192)
    except HTTPError as error:
        with error:
            return error.code, b''


def ready(release):
    manifest = read_json(release / 'manifest.json')
    expected_commit = manifest['commit']
    expected_bundle = manifest['bundle']['manifest_sha256']
    retrieval_env = (release / 'retrieval.env').read_text(encoding='utf-8')
    key = json.loads(retrieval_env.removeprefix(SECRET + '='))['FAQ_API_KEY']
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        try:
            for path, health in (('/health/live', 'live'), ('/health/retrieval', 'ok')):
                status, body = http(path)
                if status != 200:
                    raise ValueError
                identity = json.loads(body)
                if (identity.get('status') != health or identity.get('commit') != expected_commit
                        or identity.get('bundle_manifest_sha256') != expected_bundle):
                    raise ValueError
            if http('/demo')[0] != 401 or http('/api/faq/search/v3')[0] != 401:
                raise RuntimeError('A protected endpoint did not require credentials.')
            if http('/api/faq/search/v3', {'X-API-Key': key})[0] != 400:
                raise RuntimeError('Retrieval failed its authenticated startup check.')
            return
        except (OSError, ValueError):
            time.sleep(3)
    raise RuntimeError('The gateway did not serve the expected healthy app and retrieval release.')


@contextmanager
def locked():
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    if ROOT.is_symlink() or ROOT.stat().st_mode & 0o077 or ROOT.stat().st_uid != os.geteuid():
        raise RuntimeError('The release root must be private and owned by the deployment user.')
    with (ROOT / 'release.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('Another release is already running on this host.') from None
        yield


def restore(previous, candidate):
    if previous is not None:
        compose(previous, 'up', '-d', '--force-recreate', '--remove-orphans')
        ready(previous)
    else:
        compose(candidate, 'down', '--remove-orphans')
    (ROOT / 'pending').unlink()


def pointed_release(pointer):
    if not pointer.is_symlink():
        return None
    target = pointer.resolve(strict=True)
    if target.parent != (ROOT / 'releases').resolve() or not SHA.fullmatch(target.name):
        raise RuntimeError('Release pointer is outside the managed release store.')
    return target


def recover():
    current = pointed_release(ROOT / 'current')
    pending = pointed_release(ROOT / 'pending')
    if pending is not None:
        restore(current, pending)
    return current


def prepare(work, target, manifest):
    values = runtime_values(manifest['parameters'])
    download(manifest['compose']['uri'], work / 'docker-compose.yml', manifest['compose']['sha256'])
    prepared = work / 'release'
    prepared.mkdir(mode=0o700)
    for filename in ('docker-compose.yml', 'manifest.json'):
        shutil.copyfile(work / filename, prepared / filename)
    for role in ROLES:
        path = prepared / f'{role}.env'
        path.write_text(SECRET + '=' + json.dumps(values[role], ensure_ascii=True) + '\n', encoding='utf-8')
        path.chmod(0o600)
    env = {
        **{role.upper() + '_IMAGE': manifest['images'][role] for role in IMAGES},
        **{role.upper() + '_ENV_FILE': str(target / f'{role}.env') for role in ROLES},
        'APP_RELEASE_COMMIT': manifest['commit'], 'GATEWAY_BIND': GATEWAY_BIND,
    }
    (prepared / 'compose-env.json').write_text(json.dumps(env), encoding='utf-8')
    prepared.rename(target)


def pull(release, manifest, work):
    registry = manifest['images']['app'].split('/')[0]
    token = command('aws', 'ecr', 'get-login-password', '--region', REGION, capture_output=True).stdout
    config = work / 'docker'
    config.mkdir(mode=0o700)
    command('docker', '--config', str(config), 'login', '--username', 'AWS', '--password-stdin', registry,
            input=token, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    compose(release, 'pull', docker_config=config)


def apply(uri, digest):
    if not S3.fullmatch(uri) or not SHA.fullmatch(digest):
        raise ValueError('Invalid release manifest reference.')
    with locked():
        previous = recover()
        releases = ROOT / 'releases'
        releases.mkdir(exist_ok=True, mode=0o700)
        target = releases.resolve() / digest
        if target == previous:
            ready(target)
            return
        with tempfile.TemporaryDirectory(dir=ROOT) as temporary:
            work = Path(temporary)
            download(uri, work / 'manifest.json', digest)
            manifest = read_json(work / 'manifest.json')
            check_manifest(manifest, uri)
            new = not target.exists()
            if new:
                prepare(work, target, manifest)
            elif file_hash(target / 'manifest.json') != digest:
                raise RuntimeError('Stored release manifest checksum mismatch.')
            try:
                pull(target, manifest, work)
            except Exception:
                if new:
                    shutil.rmtree(target)
                raise

        pending = ROOT / 'pending'
        pending.symlink_to(target)
        try:
            compose(target, 'up', '-d', '--force-recreate', '--remove-orphans')
            ready(target)
            pending.replace(ROOT / 'current')
        except (Exception, KeyboardInterrupt) as failure:
            try:
                restore(previous, target)
            except Exception:
                raise RuntimeError('Release and rollback failed. Inspect the pending release and host health.') from None
            if new:
                shutil.rmtree(target)
            message = 'Previous release verified.' if previous else 'First release stopped.'
            raise RuntimeError(f'Release failed ({safe_error(failure)}). {message}') from None


def safe_error(error):
    if isinstance(error, subprocess.CalledProcessError):
        # Command and AWS output can contain protected configuration.
        return str(error.cmd[0]) + ' operation failed'
    if type(error) in (RuntimeError, ValueError):
        return str(error)
    return type(error).__name__


def main():
    try:
        if sys.argv[1:] == ['--recover']:
            with locked():
                recover()
            print('Pending release recovery finished.')
        elif len(sys.argv) == 3:
            apply(sys.argv[1], sys.argv[2])
            print('Release verified through the gateway.')
        else:
            sys.exit('Usage: release.py s3://bucket/manifest.json SHA256 or release.py --recover')
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(safe_error(error))


if __name__ == '__main__':
    main()
