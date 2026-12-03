"""Offline Docker integration: real install/rollback/restart, synthetic AWS boundary.

Run explicitly after building the three release images. No .env, real credentials,
AWS APIs, DCR or model endpoints are used. Ordinary unittest discovery does not run it.
"""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import subprocess
import argparse
import socket
import tempfile
import uuid
from unittest.mock import patch

import requests
from werkzeug.security import generate_password_hash

from deploy import release



def run(args):
    repository = '123456789012.dkr.ecr.eu-north-1.amazonaws.com/demo'
    images = {}
    for role in release.IMAGES:
        tag = {'app': args.app_image, 'retrieval': args.retrieval_image, 'gateway': args.gateway_image}[role]
        images[role] = subprocess.check_output(['docker', 'image', 'inspect', tag, '--format', '{{.Id}}'], text=True).strip()
    bundle = Path(args.bundle)
    bundle_hash = hashlib.sha256((bundle / 'manifest.json').read_bytes()).hexdigest()
    compose_bytes = Path('docker-compose.yml').read_bytes()
    compose_hash = hashlib.sha256(compose_bytes).hexdigest()
    parameter = {role: {'name': '/demo/runtime/' + role, 'version': '1'} for role in release.ROLES}
    credentials = {
        'app': {'API_KEY': 'fictional-dcr-key', 'OPENROUTER_API_KEY': 'fictional-model-key',
                'FAQ_API_KEY': 'fictional-search-key', 'DCR_GRAPH_ID': '1', 'DEMO_USERNAME': 'colleagues',
                'DEMO_PASSWORD_HASH': generate_password_hash('fictional-password', method='pbkdf2:sha256:600000')},
        'retrieval': {'OPENROUTER_API_KEY': 'fictional-model-key', 'FAQ_API_KEY': 'fictional-search-key'},
    }
    artifacts = {}
    plans = []
    for letter in ('a', 'b'):
        commit = letter * 40
        prefix = 's3://demo-artifacts/releases/' + commit
        manifest = {'version': 2, 'commit': commit,
                    'images': {role: repository + '@' + image for role, image in images.items()},
                    'parameters': parameter,
                    'compose': {'uri': prefix + '/docker-compose.yml', 'sha256': compose_hash},
                    'bundle': {'uri': 's3://demo-artifacts/bundles/reviewed.tar',
                               'sha256': 'c' * 64, 'manifest_sha256': bundle_hash}}
        body = json.dumps(manifest).encode()
        uri = prefix + '/manifest.json'
        artifacts[uri] = body
        artifacts[prefix + '/docker-compose.yml'] = compose_bytes
        plans.append((uri, hashlib.sha256(body).hexdigest()))


    def download(uri, destination, expected):
        content = artifacts[uri]
        assert hashlib.sha256(content).hexdigest() == expected
        destination.write_bytes(content)


    def local_compose(folder, *args, **kwargs):
        environment = {**os.environ, **release.read_json(folder / 'compose-env.json')}
        for role, image in images.items():
            environment[role.upper() + '_IMAGE'] = image
        subprocess.run(['docker', 'compose', '--env-file', '/dev/null', '--project-name', release.PROJECT,
                        '-f', str(folder / 'docker-compose.yml'), *args], env=environment, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


    real_ready = release.ready
    observed_faults = []


    def ready_with_fault(folder):
        real_ready(folder)
        if release.read_json(folder / 'manifest.json')['commit'] == 'b' * 40:
            observed_faults.append('candidate_healthy')
            raise RuntimeError('Injected failure after candidate became healthy')


    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
    base = f'http://127.0.0.1:{port}'
    result = {}
    with tempfile.TemporaryDirectory(prefix='dcr-v1-ec2-') as temporary:
        root = Path(temporary)
        with patch.object(release, 'ROOT', root), patch.object(release, 'PROJECT', 'dcrfinal' + uuid.uuid4().hex[:8]), \
             patch.object(release, 'GATEWAY_BIND', f'127.0.0.1:{port}'), patch.object(release, 'HEALTH_BASE', base), \
             patch.object(release, 'download', download), patch.object(release, 'runtime_values', return_value=credentials), \
             patch.object(release, 'pull'), patch.object(release, 'compose', local_compose):
            try:
                release.apply(*plans[0])
                current = (root / 'current').resolve()
                result['first_install'] = 'passed'
                with patch.object(release, 'ready', ready_with_fault):
                    try:
                        release.apply(*plans[1])
                        raise AssertionError('Injected update unexpectedly succeeded')
                    except RuntimeError:
                        pass
                assert observed_faults == ['candidate_healthy'], 'Candidate did not reach the injected failure point'
                assert (root / 'current').resolve() == current
                real_ready(current)
                result['failed_update_rollback'] = 'passed'
                local_compose(current, 'restart', 'app', 'retrieval', 'gateway')
                real_ready(current)
                result['container_restart'] = 'passed'

                def get_config(_index):
                    return requests.get(base + '/api/config',
                                        auth=('colleagues', 'fictional-password'), timeout=10).status_code
                with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
                    statuses = list(pool.map(get_config, range(5)))
                assert statuses == [200] * 5
                result['five_concurrent_authenticated_reads'] = statuses
                result['knowledge_manifest_sha256'] = bundle_hash
                result['scope'] = 'Real local Docker/controller; AWS artifacts/credentials/registry refs mocked; no model or DCR calls'
            finally:
                pointers = [path for path in (root / 'releases').glob('*') if path.is_dir()]
                if pointers:
                    local_compose(pointers[0], 'down', '--remove-orphans')
    print(json.dumps(result, indent=2))
    if args.output:
        with args.output.open('x') as output:
            output.write(json.dumps(result, indent=2) + '\n')
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--app-image', default='dcr-pilot-app:ci')
    parser.add_argument('--retrieval-image', default='dcr-pilot-retrieval:ci')
    parser.add_argument('--gateway-image', default='dcr-pilot-gateway:ci')
    parser.add_argument('--output', type=Path)
    return run(parser.parse_args(argv))


if __name__ == '__main__':
    main()
