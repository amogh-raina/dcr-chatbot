"""Deploy a reviewed commit and bundle to one Lightsail container service.

Runtime credentials are kept in process memory and never printed or written to
files. Lightsail deployment readers can see them, as with the current release.
"""
import base64
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

from deploy.publish import extract_bundle

REGION = 'eu-north-1'
SERVICE = 'dcr-demo-v1'
COMMIT = re.compile(r'[a-f0-9]{40}')
SHA256 = re.compile(r'[a-f0-9]{64}')


def aws(*args, payload=None):
    command = ['aws', '--region', REGION, '--output', 'json', '--no-cli-pager', *args]
    if payload is not None:
        command += ['--cli-input-json', 'file:///dev/stdin']
        if not hasattr(os, 'memfd_create'):
            raise RuntimeError('Deployment requires a Linux runner with anonymous memory files.')
        # The CLI reads its input file twice. A pipe is consumed on the first read;
        # a seekable anonymous file keeps credential-bearing JSON out of disk and argv.
        with os.fdopen(os.memfd_create('lightsail-deployment'), 'w+') as data:
            json.dump(payload, data)
            data.flush()
            data.seek(0)
            process = subprocess.run(command, stdin=data, capture_output=True, text=True, timeout=120)
    else:
        process = subprocess.run(command, capture_output=True, text=True, timeout=120)
    if process.returncode:
        # AWS errors can echo request parameters containing credentials.
        category = 'unknown error'
        match = re.search(r'An error occurred \(([A-Za-z0-9]+)\)', process.stderr)
        known_errors = {'AccessDeniedException', 'AccessDenied', 'InvalidInputException',
                        'NotFoundException', 'ServiceException', 'ThrottlingException',
                        'UnrecognizedClientException', 'ValidationException'}
        if match and match.group(1) in known_errors:
            category = match.group(1)
        elif 'Parameter validation failed' in process.stderr:
            category = 'parameter validation failed'
        elif 'Error parsing parameter' in process.stderr:
            category = 'parameter parsing failed'
        elif 'Invalid JSON' in process.stderr:
            category = 'invalid JSON'
        raise RuntimeError('AWS operation failed: ' + ' '.join(args[:2]) + ' (' + category + ')')
    return json.loads(process.stdout or '{}')


class DockerConnection(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect('/var/run/docker.sock')


def push_image(local, label, login, tag):
    registry = login['registry']
    repo = registry + '/sr'
    subprocess.run(['docker', 'tag', local, repo + ':' + tag], check=True)
    authorization = base64.urlsafe_b64encode(json.dumps({
        'username': login['username'], 'password': login['password'],
        'serveraddress': registry,
    }).encode()).decode()
    connection = DockerConnection('localhost', timeout=900)
    path = '/v1.43/images/' + urllib.parse.quote(repo, safe='') + '/push?' + urllib.parse.urlencode({'tag': tag})
    connection.request('POST', path, headers={'X-Registry-Auth': authorization})
    response = connection.getresponse()
    if response.status != 200:
        raise RuntimeError('Docker registry upload failed for ' + label)
    digest = None
    for line in response:
        item = json.loads(line)
        if 'error' in item:
            raise RuntimeError('Docker registry upload failed for ' + label)
        digest = item.get('aux', {}).get('Digest', digest)
        match = re.search(r'sha256:[0-9a-f]{64}', item.get('status', ''))
        if match:
            digest = match.group(0)
    connection.close()
    if not digest:
        raise RuntimeError('Missing uploaded image digest for ' + label)
    registered = aws('lightsail', 'register-container-image', '--service-name', SERVICE,
                     '--label', label, '--digest', digest)
    return registered['containerImage']['image']


def deploy(containers, endpoint):
    response = aws('lightsail', 'create-container-service-deployment', payload={
        'serviceName': SERVICE, 'containers': containers, 'publicEndpoint': endpoint,
    })
    return response['containerService']['nextDeployment']['version']


def wait_for_active(version):
    end = time.monotonic() + 1200
    while time.monotonic() < end:
        service = aws('lightsail', 'get-container-services', '--service-name', SERVICE)['containerServices'][0]
        current, pending = service.get('currentDeployment', {}), service.get('nextDeployment', {})
        if current.get('version') == version and current.get('state') == 'ACTIVE':
            return service['url']
        if pending.get('version') == version and pending.get('state') == 'FAILED':
            raise RuntimeError('Lightsail rejected the new deployment; the previous deployment is retained.')
        if not pending:
            versions = aws('lightsail', 'get-container-service-deployments', '--service-name', SERVICE)
            if any(item.get('version') == version and item.get('state') == 'FAILED'
                   for item in versions.get('deployments', [])):
                raise RuntimeError('Lightsail rejected the new deployment; the previous deployment is retained.')
        time.sleep(10)
    raise RuntimeError('Timed out waiting for Lightsail; inspect its deployment state before retrying.')


def public_checks(url, commit, manifest_hash):
    base = url.rstrip('/')
    for path, expected in (('/health/live', 'live'), ('/health/retrieval', 'ok')):
        with urllib.request.urlopen(base + path, timeout=20) as response:
            value = json.load(response)
        if (value.get('status') != expected or value.get('commit') != commit
                or value.get('bundle_manifest_sha256') != manifest_hash):
            raise RuntimeError('Hosted release identity mismatch on ' + path)
    for path in ('/demo', '/api/faq/search/v3'):
        try:
            urllib.request.urlopen(base + path, timeout=20)
        except urllib.error.HTTPError as error:
            if error.code == 401:
                continue
        raise RuntimeError('A protected endpoint did not deny unauthenticated access.')


def main():
    commit = os.environ['GITHUB_SHA']
    bundle_hash = os.environ['KNOWLEDGE_BUNDLE_SHA256']
    bundle_uri = os.environ['KNOWLEDGE_BUNDLE_URI']
    parameter_version = os.environ['RUNTIME_PARAMETER_VERSION']
    run = os.environ['GITHUB_RUN_ID'] + '-' + os.environ['GITHUB_RUN_ATTEMPT']
    if (not COMMIT.fullmatch(commit) or not SHA256.fullmatch(bundle_hash)
            or not re.fullmatch(r'[0-9]+-[0-9]+', run) or not re.fullmatch(r'[1-9][0-9]*', parameter_version)
            or not re.fullmatch(r's3://[a-z0-9.-]+/bundles/[a-zA-Z0-9._/-]+', bundle_uri)):
        raise ValueError('Invalid release identity or bundle location.')

    service = aws('lightsail', 'get-container-services', '--service-name', SERVICE)['containerServices'][0]
    previous = service.get('currentDeployment')
    if service.get('state') != 'RUNNING' or not previous or previous.get('state') != 'ACTIVE':
        raise RuntimeError('Expected an active previous deployment before release.')
    # Preserve the complete previous deployment in memory for rollback. Never log it.
    previous_containers, previous_endpoint = previous['containers'], previous['publicEndpoint']
    with urllib.request.urlopen(service['url'].rstrip('/') + '/health/live', timeout=20) as response:
        old_identity = json.load(response)
    old_commit = old_identity.get('commit', '')
    old_manifest = old_identity.get('bundle_manifest_sha256', '')
    if not COMMIT.fullmatch(old_commit) or not SHA256.fullmatch(old_manifest):
        raise RuntimeError('Previous deployment identity is unavailable.')
    public_checks(service['url'], old_commit, old_manifest)
    parameter = aws('ssm', 'get-parameter', '--name', '/dcr-demo-v1/runtime/bootstrap:' + parameter_version,
                    '--with-decryption')
    values = json.loads(parameter['Parameter']['Value'])
    app_keys = ('API_KEY', 'OPENROUTER_API_KEY', 'FAQ_API_KEY', 'DCR_GRAPH_ID', 'DEMO_USERNAME', 'DEMO_PASSWORD_HASH')
    if any(not isinstance(values.get(k), str) or not values[k] for k in app_keys):
        raise ValueError('Required runtime configuration is incomplete.')
    app = {key: values[key] for key in (*app_keys, 'TOKEN') if key in values}
    retrieval = {key: values[key] for key in ('OPENROUTER_API_KEY', 'FAQ_API_KEY')}

    with tempfile.TemporaryDirectory(prefix='dcr-lightsail-') as temporary:
        root = Path(temporary)
        archive = root / 'bundle.tar'
        subprocess.run(['aws', 's3', 'cp', bundle_uri, str(archive), '--region', REGION, '--only-show-errors'],
                       check=True)
        if hashlib.sha256(archive.read_bytes()).hexdigest() != bundle_hash:
            raise ValueError('Bundle archive checksum mismatch.')
        bundle = root / 'bundle'
        manifest_hash = extract_bundle(archive, bundle_hash, bundle)
        for role in ('app', 'retrieval', 'gateway'):
            options = ['--target', 'lightsail-gateway'] if role == 'gateway' else [
                '--target', role + '-release', '--build-context', 'release_bundle=' + str(bundle)]
            subprocess.run(['docker', 'build', '--platform', 'linux/amd64', '--provenance=false', '--sbom=false',
                            *options, '-t', 'dcr-release-' + role + ':local', '.'], check=True)
        login = aws('lightsail', 'create-container-service-registry-login')['registryLogin']
        images = {role: push_image('dcr-release-' + role + ':local', role, login, run + '-' + role)
                  for role in ('app', 'retrieval', 'gateway')}
    identity = {'APP_RELEASE_COMMIT': commit}
    containers = {
        'gateway': {'image': images['gateway'], 'ports': {'8080': 'HTTP'}},
        'app': {'image': images['app'], 'ports': {'8081': 'HTTP'},
                'command': ['python', '-c', "from waitress import serve; from app import create_app; serve(create_app(), host='0.0.0.0', port=8081, threads=8)"],
                'environment': {**identity, 'DCR_RUNTIME_CONFIG_JSON': json.dumps(app)}},
        'retrieval': {'image': images['retrieval'], 'ports': {'8090': 'HTTP'},
                      'environment': {**identity, 'DCR_RUNTIME_CONFIG_JSON': json.dumps(retrieval)}},
    }
    endpoint = {'containerName': 'gateway', 'containerPort': 8080,
                'healthCheck': {'path': '/health/live', 'successCodes': '200', 'healthyThreshold': 2,
                                'unhealthyThreshold': 5, 'timeoutSeconds': 10, 'intervalSeconds': 20}}
    next_version = deploy(containers, endpoint)
    url = wait_for_active(next_version)
    try:
        public_checks(url, commit, manifest_hash)
    except (OSError, ValueError, RuntimeError):
        # Recreate the complete previous image/configuration set if public checks fail.
        rollback_version = deploy(previous_containers, previous_endpoint)
        rollback_url = wait_for_active(rollback_version)
        public_checks(rollback_url, old_commit, old_manifest)
        raise RuntimeError('Public checks failed; the previous deployment was reactivated.') from None
    print('Lightsail release passed public identity and access checks.')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
        # Avoid exception details from subprocesses or network responses that may include secrets.
        print('Release failed:', str(exc) if isinstance(exc, (ValueError, RuntimeError)) else type(exc).__name__)
        raise SystemExit(1)
