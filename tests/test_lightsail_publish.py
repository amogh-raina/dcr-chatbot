"""Focused checks for Lightsail release version and access verification."""
import io
import hashlib
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
import urllib.error
from unittest.mock import patch

from deploy.lightsail import publish


class LightsailPublishTests(unittest.TestCase):
    def test_aws_errors_report_only_safe_categories(self):
        for stderr, category in [
            ('An error occurred (AccessDeniedException): fictional-secret', 'AccessDeniedException'),
            ('Parameter validation failed: fictional-secret', 'parameter validation failed'),
            ('An error occurred (fictionalSecret): fictional-secret', 'unknown error'),
        ]:
            with self.subTest(category=category), patch.object(
                    publish.subprocess, 'run', return_value=SimpleNamespace(returncode=1, stderr=stderr)):
                with self.assertRaises(RuntimeError) as error:
                    publish.aws('lightsail', 'create-container-service-deployment')
                self.assertIn(category, str(error.exception))
                self.assertNotIn('fictional', str(error.exception))

    def test_payload_is_sent_via_seekable_anonymous_input(self):
        with tempfile.TemporaryFile() as backing:
            def run(command, *, stdin, **kwargs):
                self.assertEqual(json.load(stdin), {'test': 'fictional'})
                stdin.seek(0)
                self.assertEqual(json.load(stdin), {'test': 'fictional'})
                self.assertIn('file:///dev/stdin', command)
                return SimpleNamespace(returncode=0, stdout='{}')
            with patch.object(publish.os, 'memfd_create', return_value=os.dup(backing.fileno()), create=True), \
                    patch.object(publish.subprocess, 'run', side_effect=run):
                self.assertEqual(publish.aws('lightsail', 'create-container-service-deployment',
                                             payload={'test': 'fictional'}), {})

    def test_github_trust_is_restricted_to_main_and_production(self):
        path = Path('deploy/lightsail/github-oidc-trust.json')
        statement = json.loads(path.read_text())['Statement'][0]
        conditions = statement['Condition']['StringEquals']
        self.assertEqual(conditions['token.actions.githubusercontent.com:ref'], 'refs/heads/main')
        self.assertEqual(conditions['token.actions.githubusercontent.com:sub'],
                         'repo:amogh-raina@46671307/dcr-chatbot@1367837453:environment:production')

    def test_uses_version_returned_by_lightsail(self):
        with patch.object(publish, 'aws', return_value={'containerService': {'nextDeployment': {'version': 17}}}) as call:
            version = publish.deploy({'gateway': {'image': ':example'}}, {'containerName': 'gateway'})
        self.assertEqual(version, 17)
        self.assertEqual(call.call_args.kwargs['payload']['serviceName'], 'dcr-demo-v1')

    def test_failed_deployment_is_detected_after_pending_disappears(self):
        responses = [
            {'containerServices': [{'currentDeployment': {'version': 1, 'state': 'ACTIVE'}}]},
            {'deployments': [{'version': 4, 'state': 'FAILED'}]},
        ]
        with patch.object(publish, 'aws', side_effect=responses):
            with self.assertRaisesRegex(RuntimeError, 'previous deployment is retained'):
                publish.wait_for_active(4)

    def test_public_checks_require_matching_identity_and_denial(self):
        commit, manifest = 'a' * 40, 'b' * 64
        def response(url, timeout):
            if url.endswith('/demo') or url.endswith('/api/faq/search/v3'):
                raise urllib.error.HTTPError(url, 401, 'denied', {}, None)
            status = 'ok' if url.endswith('/health/retrieval') else 'live'
            return io.BytesIO(json.dumps({'status': status, 'commit': commit,
                                          'bundle_manifest_sha256': manifest}).encode())
        with patch('urllib.request.urlopen', side_effect=response):
            publish.public_checks('https://example.invalid/', commit, manifest)
            with self.assertRaisesRegex(RuntimeError, 'identity mismatch'):
                publish.public_checks('https://example.invalid/', 'c' * 40, manifest)

    def test_failed_public_check_redeploys_and_checks_previous_release(self):
        old_commit, old_manifest, new_commit = 'a' * 40, 'b' * 64, 'c' * 40
        identity = {'commit': old_commit, 'bundle_manifest_sha256': old_manifest}
        old = {'version': 1, 'state': 'ACTIVE', 'containers': {'old': {'image': ':old'}},
               'publicEndpoint': {'containerName': 'old'}}
        service = {'state': 'RUNNING', 'currentDeployment': old, 'url': 'https://example.invalid/'}
        credentials = {key: 'fictional' for key in ('API_KEY', 'OPENROUTER_API_KEY', 'FAQ_API_KEY',
                                                      'DCR_GRAPH_ID', 'DEMO_USERNAME', 'DEMO_PASSWORD_HASH')}
        def aws(*args, **kwargs):
            if args[1] == 'get-container-services':
                return {'containerServices': [service]}
            if args[1] == 'get-parameter':
                return {'Parameter': {'Value': json.dumps(credentials)}}
            if args[1] == 'create-container-service-registry-login':
                return {'registryLogin': {}}
            raise AssertionError(args)
        def run(command, **kwargs):
            if command[:3] == ['aws', 's3', 'cp']:
                from pathlib import Path
                Path(command[4]).write_bytes(b'bundle')
        environment = {'GITHUB_SHA': new_commit, 'KNOWLEDGE_BUNDLE_SHA256': hashlib.sha256(b'bundle').hexdigest(),
                       'KNOWLEDGE_BUNDLE_URI': 's3://bucket/bundles/test.tar', 'GITHUB_RUN_ID': '1',
                       'GITHUB_RUN_ATTEMPT': '1', 'RUNTIME_PARAMETER_VERSION': '1'}
        with patch.dict(os.environ, environment), patch.object(publish, 'aws', side_effect=aws), \
             patch('urllib.request.urlopen', return_value=io.BytesIO(json.dumps(identity).encode())), \
             patch.object(publish.subprocess, 'run', side_effect=run), \
             patch.object(publish, 'extract_bundle', return_value='d' * 64), \
             patch.object(publish, 'push_image', return_value=':new'), \
             patch.object(publish, 'deploy', side_effect=[2, 3]) as deploy, \
             patch.object(publish, 'wait_for_active', return_value='https://example.invalid/'), \
             patch.object(publish, 'public_checks', side_effect=[None, RuntimeError('bad candidate'), None]) as check:
            with self.assertRaisesRegex(RuntimeError, 'previous deployment was reactivated'):
                publish.main()
        self.assertEqual(deploy.call_args_list[1].args, (old['containers'], old['publicEndpoint']))
        self.assertEqual(check.call_args_list[2].args[1:], (old_commit, old_manifest))


if __name__ == '__main__':
    unittest.main()
