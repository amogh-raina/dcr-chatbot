import json
import os
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from dcrai import registry
from dcrai.release_config import REQUIRED_ENV, activate_release


class ReleaseConfigTests(unittest.TestCase):
    def setUp(self):
        self.previous = registry._release_settings
        registry._release_settings = None

    def tearDown(self):
        registry._release_settings = self.previous

    @patch('dcrai.release_config.load_dotenv')
    def test_release_overrides_environment_and_is_immutable(self, _load):
        with patch.dict(os.environ, {'CONVERSATION_V3': '0'}, clear=True):
            release = activate_release()
            self.assertEqual(registry.get('DEMO_VERSION'), '1.0.0')
            self.assertNotIn('CONVERSATION_V3', registry.SETTINGS)
            self.assertEqual(registry.get('FAQ_INTERNAL_CANDIDATES'), 20)
            self.assertEqual(release['embeddings']['provider'], 'deepinfra/us')
            with self.assertRaises(TypeError):
                release['settings']['DEMO_VERSION'] = '0.0.0'

    @patch('dcrai.release_config.load_dotenv')
    def test_validated_startup_names_obsolete_and_missing_without_values(self, _load):
        with patch.dict(os.environ, {'CONVERSATION_V3': 'private-value'}, clear=True):
            with self.assertRaises(ValueError) as error:
                activate_release(validate_secrets=True)
        message = str(error.exception)
        self.assertIn('CONVERSATION_V3', message)
        self.assertIn('API_KEY', message)
        self.assertNotIn('private-value', message)
        self.assertIsNone(registry._release_settings)

    @patch('dcrai.release_config.load_dotenv')
    def test_validated_startup_accepts_minimal_environment(self, _load):
        with patch.dict(os.environ, {**dict.fromkeys(REQUIRED_ENV, 'test-value'),
                                    'FAQ_API_PORT': '8091',
                                    'KNOWLEDGE_BUNDLE_DIR': '/tmp/bundle'}, clear=True):
            activate_release(validate_secrets=True)
            self.assertEqual(registry.get('OPENROUTER_REASONING_EFFORT'), 'none')
            self.assertEqual(registry.get('CONVERSATION_MODEL_MAX_ATTEMPTS'), 2)
            self.assertEqual(registry.get('DEMO_VERSION'), '1.0.0')

    @patch('dcrai.release_config.load_dotenv')
    def test_retrieval_role_does_not_require_app_credentials(self, _load):
        with patch.dict(os.environ, {'OPENROUTER_API_KEY': 'fictional', 'FAQ_API_KEY': 'fictional'}, clear=True):
            activate_release(validate_secrets=True, role='retrieval')
        self.assertEqual(registry.get('DEMO_VERSION'), '1.0.0')

    @patch('dcrai.release_config.load_dotenv')
    def test_retrieval_role_rejects_retired_auth_without_printing_value(self, _load):
        with patch.dict(os.environ, {'OPENROUTER_API_KEY': 'fictional', 'FAQ_API_KEY': 'fictional',
                                    'FAQ_API_EXTRA_KEYS': 'private-value'}, clear=True):
            with self.assertRaises(ValueError) as error:
                activate_release(validate_secrets=True, role='retrieval')
        self.assertIn('FAQ_API_EXTRA_KEYS', str(error.exception))
        self.assertNotIn('private-value', str(error.exception))

    @patch('dcrai.release_config.load_dotenv')
    def test_private_service_json_populates_only_the_service_credentials(self, _load):
        values = {'OPENROUTER_API_KEY': 'fictional-model-key', 'FAQ_API_KEY': 'fictional-search-key'}
        with patch.dict(os.environ, {'DCR_RUNTIME_CONFIG_JSON': json.dumps(values)}, clear=True):
            activate_release(validate_secrets=True, role='retrieval')
            self.assertEqual(os.environ['FAQ_API_KEY'], values['FAQ_API_KEY'])
            self.assertNotIn('API_KEY', os.environ)
            self.assertNotIn('fictional-search-key', str(registry.snapshot()))

    @patch('dcrai.release_config.load_dotenv')
    def test_service_json_rejects_foreign_fields_and_conflicting_sources(self, _load):
        for environment in (
                {'DCR_RUNTIME_CONFIG_JSON': json.dumps({'API_KEY': 'private-value'})},
                {'DCR_RUNTIME_CONFIG_JSON': json.dumps({'FAQ_API_KEY': 'private-value'}), 'FAQ_API_KEY': 'other'},
                {'DCR_RUNTIME_CONFIG_JSON': 'not json'},
        ):
            with self.subTest(environment_names=list(environment)), patch.dict(os.environ, environment, clear=True):
                with self.assertRaises(ValueError) as error:
                    activate_release(validate_secrets=True, role='retrieval')
                self.assertNotIn('private-value', str(error.exception))

    @patch('dcrai.release_config.load_dotenv')
    def test_invalid_release_schema_fails_before_activation(self, _load):
        from dcrai.release_config import RELEASE_PATH
        data = json.loads(RELEASE_PATH.read_text())
        data['conversation']['model_max_attempts'] = True
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'release.json'
            path.write_text(json.dumps(data))
            with patch('dcrai.release_config.RELEASE_PATH', path):
                with self.assertRaisesRegex(ValueError, 'type'):
                    activate_release()
        self.assertIsNone(registry._release_settings)

    def test_retired_version_setting_is_not_part_of_the_registry(self):
        with patch.dict(os.environ, {'CONVERSATION_V3': '1'}, clear=True):
            with self.assertRaises(KeyError):
                registry.get('CONVERSATION_V3')


if __name__ == '__main__':
    unittest.main()
