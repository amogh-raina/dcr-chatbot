"""Offline checks for artifact validation and whole-host release recovery."""
from contextlib import ExitStack
import fcntl
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import Mock, patch

from deploy import publish, release

BUCKET = 's3://example-bucket'
MANIFEST_URI = BUCKET + '/releases/commit/id/manifest.json'
COMMIT = 'a' * 40
BUNDLE = 'b' * 64
IMAGE = '123456789012.dkr.ecr.eu-north-1.amazonaws.com/example@sha256:' + 'c' * 64
PARAMETERS = {role: {'name': f'/stack/runtime/{role}', 'version': '2'} for role in release.ROLES}
SECRETS = {role: {key: 'synthetic' for key in release.REQUIRED[role]} for role in release.ROLES}


def manifest():
    return {
        'version': 2, 'commit': COMMIT,
        'images': dict.fromkeys(release.IMAGES, IMAGE),
        'parameters': PARAMETERS,
        'compose': {'uri': MANIFEST_URI.replace('manifest.json', 'docker-compose.yml'), 'sha256': 'd' * 64},
        'bundle': {'uri': BUCKET + '/bundles/reviewed.tar', 'sha256': 'e' * 64, 'manifest_sha256': BUNDLE},
    }


class ArchiveTest(unittest.TestCase):
    def make_archive(self, root, extra=None, link=None):
        path = root / 'bundle.tar'
        with tarfile.open(path, 'w') as archive:
            for name in sorted(publish.FILES) + ([extra] if extra else []):
                member = tarfile.TarInfo(name)
                if name == link:
                    member.type = tarfile.SYMTYPE
                    member.linkname = '../escape'
                    archive.addfile(member)
                else:
                    member.size = 1
                    archive.addfile(member, BytesIO(b'x'))
        return path, hashlib.sha256(path.read_bytes()).hexdigest()

    def test_exact_reviewed_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path, digest = self.make_archive(root)
            context = root / 'context'
            self.assertEqual(publish.extract_bundle(path, digest, context), hashlib.sha256(b'x').hexdigest())
            self.assertEqual({item.name for item in context.iterdir()}, publish.FILES)

    def test_rejects_unreviewed_digest_before_extracting(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path, _ = self.make_archive(root)
            with self.assertRaisesRegex(ValueError, 'checksum mismatch'):
                publish.extract_bundle(path, '0' * 64, root / 'context')
            self.assertFalse((root / 'context').exists())

    def test_rejects_extra_duplicate_and_link_entries(self):
        for options in ({'extra': '../escape'}, {'extra': 'manifest.json'}, {'link': 'manifest.json'}):
            with self.subTest(options=options), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                path, digest = self.make_archive(root, **options)
                with self.assertRaisesRegex(ValueError, 'exactly five regular files'):
                    publish.extract_bundle(path, digest, root / 'context')
                self.assertFalse((root / 'context').exists())


class RuntimeTest(unittest.TestCase):
    def response(self, values=SECRETS, version=2):
        return Mock(stdout=json.dumps({'Parameters': [
            {'Name': PARAMETERS[role]['name'], 'Version': version, 'Type': 'SecureString',
             'Value': json.dumps(values[role])} for role in release.ROLES
        ]}))

    def test_fetches_exact_versions_and_preserves_role_boundaries(self):
        with patch.object(release, 'command', return_value=self.response()) as command:
            self.assertEqual(release.runtime_values(PARAMETERS), SECRETS)
        self.assertIn('/stack/runtime/app:2', command.call_args.args)
        self.assertIn('/stack/runtime/retrieval:2', command.call_args.args)
        self.assertTrue(command.call_args.kwargs['capture_output'])

    def test_rejects_wrong_parameter_version_secret_set_or_key(self):
        for result in (
            self.response(version=3),
            self.response({**SECRETS, 'retrieval': {**SECRETS['retrieval'], 'API_KEY': 'private'}}),
            self.response({**SECRETS, 'retrieval': {**SECRETS['retrieval'], 'FAQ_API_KEY': 'different'}}),
        ):
            with self.subTest(), patch.object(release, 'command', return_value=result):
                with self.assertRaisesRegex(ValueError, 'credential schemas') as error:
                    release.runtime_values(PARAMETERS)
                self.assertNotIn('private', str(error.exception))

    def test_empty_optional_bearer_token_keeps_the_app_key_fallback(self):
        values = {**SECRETS, 'app': {**SECRETS['app'], 'TOKEN': ''}}
        with patch.object(release, 'command', return_value=self.response(values)):
            self.assertEqual(release.runtime_values(PARAMETERS)['app']['TOKEN'], '')

    def test_readiness_checks_gateway_routing_release_identity_and_credentials(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder)
            (target / 'manifest.json').write_text(json.dumps(manifest()))
            (target / 'retrieval.env').write_text(release.SECRET + '=' + json.dumps(SECRETS['retrieval']) + '\n')
            statuses = {
                path: (200, json.dumps({'status': status, 'commit': COMMIT,
                                        'bundle_manifest_sha256': BUNDLE}).encode())
                for path, status in (('/health/live', 'live'), ('/health/retrieval', 'ok'))
            }

            def endpoint(path, headers=None):
                if path in statuses:
                    return statuses[path]
                return (400 if headers else 401), b''

            with patch.object(release, 'http', side_effect=endpoint) as http:
                release.ready(target)
            self.assertEqual(http.call_args.args, ('/api/faq/search/v3', {'X-API-Key': 'synthetic'}))


class DeploymentTest(unittest.TestCase):
    def fixture(self, root, previous):
        previous_path = root / 'releases' / ('1' * 64)
        if previous:
            previous_path.mkdir(parents=True)
            (root / 'current').symlink_to(previous_path)
        payload = json.dumps(manifest())
        digest = hashlib.sha256(payload.encode()).hexdigest()
        target = root / 'releases' / digest

        def download(uri, destination, _digest):
            destination.write_text(payload if uri.endswith('/manifest.json') else 'compose')

        return previous_path, target, download

    def exercise(self, with_previous=True, fail=False, rollback_fails=False):
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as patches:
            root = Path(tmp).resolve()
            previous, target, download = self.fixture(root, with_previous)
            patches.enter_context(patch.object(release, 'ROOT', root))
            patches.enter_context(patch.object(release, 'download', download))
            patches.enter_context(patch.object(release, 'runtime_values', return_value=SECRETS))
            pull = patches.enter_context(patch.object(release, 'pull'))
            compose = patches.enter_context(patch.object(
                release, 'compose', side_effect=[None, RuntimeError('docker failed')] if rollback_fails else None))
            ready = patches.enter_context(patch.object(
                release, 'ready', side_effect=[RuntimeError('unhealthy'), None] if fail else None))
            if fail:
                reason = ('rollback failed' if rollback_fails else
                          'Previous release verified' if with_previous else 'First release stopped')
                with self.assertRaisesRegex(RuntimeError, reason):
                    release.apply(MANIFEST_URI, target.name)
                self.assertEqual((root / 'pending').exists(), rollback_fails)
                self.assertEqual(target.exists(), rollback_fails)
                self.assertEqual(compose.call_args.args[:2],
                                 (previous, 'up') if with_previous else (target, 'down'))
                if with_previous:
                    self.assertEqual((root / 'current').resolve(), previous)
                else:
                    self.assertFalse((root / 'current').exists())
            else:
                release.apply(MANIFEST_URI, target.name)
                self.assertEqual((root / 'current').resolve(), target)
                self.assertFalse((root / 'pending').exists())
                self.assertEqual((target / 'app.env').stat().st_mode & 0o777, 0o600)
                self.assertNotIn('DEMO_PASSWORD_HASH', (target / 'retrieval.env').read_text())
                release.apply(MANIFEST_URI, target.name)
                self.assertEqual(compose.call_count, 1)
                self.assertEqual(ready.call_count, 2)
            self.assertEqual(pull.call_count, 1)

    def test_successfully_applies_and_reuses_a_verified_release(self):
        self.exercise()

    def test_failed_release_restores_previous_set(self):
        self.exercise(fail=True)

    def test_failed_first_release_stops_the_set(self):
        self.exercise(with_previous=False, fail=True)

    def test_failed_rollback_preserves_pending_release_for_recovery(self):
        self.exercise(fail=True, rollback_fails=True)

    def test_restart_of_controller_restores_pending_release(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(release, 'ROOT', Path(tmp).resolve()):
            root = Path(tmp).resolve()
            previous, candidate, _download = self.fixture(root, previous=True)
            candidate.mkdir()
            (root / 'pending').symlink_to(candidate)
            with patch.object(release, 'compose') as compose, patch.object(release, 'ready') as ready:
                with release.locked():
                    self.assertEqual(release.recover(), previous)
                compose.assert_called_once_with(previous, 'up', '-d', '--force-recreate', '--remove-orphans')
                ready.assert_called_once_with(previous)
            self.assertFalse((root / 'pending').exists())

    def test_host_lock_rejects_concurrent_release(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(release, 'ROOT', Path(tmp)):
            with (Path(tmp) / 'release.lock').open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                with self.assertRaisesRegex(RuntimeError, 'already running'):
                    release.apply(MANIFEST_URI, 'a' * 64)


class NetworkBootstrapTest(unittest.TestCase):
    def test_template_embeds_reviewed_route_script(self):
        template = Path('deploy/infrastructure.yaml').read_text()
        embedded = template.split("          cat > /usr/local/sbin/dcr-egress-route <<'ROUTE'\n", 1)[1].split('          ROUTE\n', 1)[0]
        self.assertEqual(''.join(line[10:] for line in embedded.splitlines(keepends=True)),
                         Path('deploy/egress-route.sh').read_text())

    def test_route_selects_public_subnet_interface(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            ip = tmp / 'ip'
            ip.write_text("#!/bin/sh\nif [ \"$1\" = -o ]; then\n"
                          "  printf '%s\\n' '2: ens5 inet 10.72.0.12/24 scope global ens5' "
                          "'3: ens6 inet 10.72.1.25/24 scope global ens6'\n"
                          "else printf '%s\\n' \"$*\" > \"$ROUTE_CAPTURE\"; fi\n")
            ip.chmod(0o755)
            capture = tmp / 'route'
            env = {**os.environ, 'PATH': str(tmp) + ':' + os.environ['PATH'], 'ROUTE_CAPTURE': str(capture)}
            subprocess.run(['bash', 'deploy/egress-route.sh'], check=True, env=env)
            self.assertEqual(capture.read_text().strip(),
                             '-4 route replace default via 10.72.1.1 dev ens6 src 10.72.1.25 metric 50')


if __name__ == '__main__':
    unittest.main()
