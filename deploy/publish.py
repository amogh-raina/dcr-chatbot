"""Publish one commit, reviewed FAQ bundle, and runtime version pair to the EC2 host."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import time

from deploy.release import COMMIT, IMAGE, IMAGES, REGION, ROLES, S3, SHA, file_hash, parameter_selector

FILES = {'manifest.json', 'faq_qa_records.json', 'faq_embeddings.npy',
         'faq_embeddings_meta.json', 'questions_answers.txt'}
REPOSITORY = re.compile(r'[0-9]{12}\.dkr\.ecr\.eu-north-1\.amazonaws\.com/[a-z0-9._/-]+')
RUN_ID = re.compile(r'[1-9][0-9]{0,19}')


def extract_bundle(path, expected_hash, destination):
    if file_hash(path) != expected_hash:
        raise ValueError('Reviewed bundle archive checksum mismatch.')
    with tarfile.open(path, mode='r:') as archive:
        members = archive.getmembers()
        if (len(members) != len(FILES) or {member.name for member in members} != FILES
                or any(member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE) for member in members)):
            raise ValueError('Reviewed archive must contain exactly five regular files at its root.')
        destination.mkdir(mode=0o755)
        for member in members:
            extracted = destination / member.name
            with archive.extractfile(member) as source, extracted.open('xb') as target:
                shutil.copyfileobj(source, target)
            extracted.chmod(0o644)
        destination.chmod(0o755)
    return file_hash(destination / 'manifest.json')


def aws(*args):
    response = subprocess.run(['aws', '--region', REGION, '--output', 'json', '--no-cli-pager', *args],
                              check=True, capture_output=True, text=True, timeout=90)
    return json.loads(response.stdout)


def put(bucket, key, path, content_type):
    aws('s3api', 'put-object', '--bucket', bucket, '--key', key, '--body', str(path),
        '--content-type', content_type, '--if-none-match', '*')


def build_images(repository, prefix, bundle):
    tags = {role: f'{repository}:{prefix}-{role}' for role in IMAGES}
    for role in ('retrieval', 'app', 'gateway'):
        options = ['--target', 'gateway'] if role == 'gateway' else [
            '--target', f'{role}-release', '--build-context', f'release_bundle={bundle}']
        subprocess.run(['docker', 'build', '--platform', 'linux/amd64', '--provenance=false', '--sbom=false',
                        *options, '--tag', tags[role], '.'], check=True)

    registry, name = repository.split('/', 1)
    with subprocess.Popen(['aws', 'ecr', 'get-login-password', '--region', REGION], stdout=subprocess.PIPE) as token:
        subprocess.run(['docker', 'login', '--username', 'AWS', '--password-stdin', registry],
                       stdin=token.stdout, check=True)
        if token.wait():
            raise RuntimeError('ECR token request failed.')

    images = {}
    for role, tag in tags.items():
        subprocess.run(['docker', 'push', tag], check=True)
        details = aws('ecr', 'describe-images', '--repository-name', name, '--image-ids', f'imageTag={tag.split(":")[-1]}')
        digest = details['imageDetails'][0]['imageDigest']
        image = f'{repository}@{digest}'
        if not IMAGE.fullmatch(image):
            raise ValueError('ECR did not supply an image digest.')
        images[role] = image
    return images


def invoke(instance, controller_uri, controller_hash, manifest_uri, manifest_hash):
    shell = (
        'set -eu\n'
        'script=$(mktemp /tmp/dcr-release.XXXXXX)\n'
        'trap \'rm -f "$script"\' EXIT\n'
        f'aws s3 cp {shlex.quote(controller_uri)} "$script" --region {REGION} --only-show-errors\n'
        f'printf "%s  %s\\n" {shlex.quote(controller_hash)} "$script" | sha256sum -c -\n'
        f'python3.12 "$script" {shlex.quote(manifest_uri)} {shlex.quote(manifest_hash)}'
    )
    parameters = json.dumps({'commands': [shell], 'executionTimeout': ['1000']})
    request = aws('ssm', 'send-command', '--instance-ids', instance,
                  '--document-name', 'AWS-RunShellScript', '--parameters', parameters)
    command_id = request['Command']['CommandId']
    print(f'SSM command {command_id} started.', flush=True)
    deadline = time.monotonic() + 1100
    while time.monotonic() < deadline:
        try:
            result = aws('ssm', 'get-command-invocation', '--command-id', command_id, '--instance-id', instance)
        except subprocess.CalledProcessError as error:
            if 'InvocationDoesNotExist' not in (error.stderr or ''):
                raise
        else:
            status = result['Status']
            if status == 'Success':
                return
            if status not in {'Pending', 'InProgress', 'Delayed', 'Cancelling'}:
                raise RuntimeError(f'SSM command {command_id} ended in {status}. Inspect the command for host recovery status.')
        time.sleep(8)
    raise RuntimeError(f'SSM command {command_id} timed out on the runner. Inspect the host before retrying.')


def publish(work):
    env = os.environ
    repository, bucket, instance = env['REPOSITORY'], env['BUCKET'], env['INSTANCE_ID']
    bundle_uri, bundle_hash = env['BUNDLE_URI'], env['BUNDLE_SHA']
    commit, run, attempt = env['GITHUB_SHA'], env['GITHUB_RUN_ID'], env['GITHUB_RUN_ATTEMPT']
    if (not REPOSITORY.fullmatch(repository) or not re.fullmatch(r'i-[a-f0-9]{17}', instance)
            or not S3.fullmatch(bundle_uri) or not bundle_uri.startswith(f's3://{bucket}/bundles/')
            or not SHA.fullmatch(bundle_hash) or not COMMIT.fullmatch(commit)
            or not RUN_ID.fullmatch(run) or not RUN_ID.fullmatch(attempt)):
        raise ValueError('Invalid release destination, commit, run IDs or bundle reference.')
    parameters = {
        role: {field: env[f'{role.upper()}_RUNTIME_PARAMETER_{field.upper()}'] for field in ('name', 'version')}
        for role in ROLES
    }
    for role in ROLES:
        parameter_selector(**parameters[role], role=role)
    if parameters['app']['name'].split('/')[1] != parameters['retrieval']['name'].split('/')[1]:
        raise ValueError('Runtime parameters must use the same stack prefix.')

    archive = work / 'bundle.tar'
    aws('s3api', 'get-object', '--bucket', bucket, '--key', bundle_uri.removeprefix(f's3://{bucket}/'), str(archive))
    bundle = work / 'knowledge'
    manifest_hash = extract_bundle(archive, bundle_hash, bundle)
    images = build_images(repository, f'{commit}-{run}-{attempt}', bundle)
    prefix = f'releases/{commit}/{run}-{attempt}'
    compose = Path('docker-compose.yml')
    controller = Path('deploy/release.py')
    put(bucket, f'{prefix}/{compose.name}', compose, 'application/yaml')
    put(bucket, f'{prefix}/{controller.name}', controller, 'text/x-python')
    manifest = {
        'version': 2, 'commit': commit, 'images': images, 'parameters': parameters,
        'bundle': {'uri': bundle_uri, 'sha256': bundle_hash, 'manifest_sha256': manifest_hash},
        'compose': {'uri': f's3://{bucket}/{prefix}/{compose.name}', 'sha256': file_hash(compose)},
    }
    path = work / 'manifest.json'
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    put(bucket, f'{prefix}/{path.name}', path, 'application/json')
    manifest_uri = f's3://{bucket}/{prefix}/{path.name}'
    print(f'Starting release described by {manifest_uri}', flush=True)
    invoke(instance, f's3://{bucket}/{prefix}/{controller.name}', file_hash(controller), manifest_uri, file_hash(path))
    print('EC2 release verified through the gateway.', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('work', type=Path)
    args = parser.parse_args()
    try:
        publish(args.work)
    except subprocess.CalledProcessError as error:
        command = error.cmd[0]
        action = ' '.join(error.cmd[6:8]) if command == 'aws' else error.cmd[1]
        sys.exit(f'{command} {action} failed.')
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.TimeoutExpired, tarfile.TarError) as error:
        sys.exit(str(error) if isinstance(error, (ValueError, RuntimeError)) else type(error).__name__)


if __name__ == '__main__':
    main()
