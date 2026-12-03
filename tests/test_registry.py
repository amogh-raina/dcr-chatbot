"""Registry: settings table, version id, snapshot file, readers (spec 02, T1 and T2). No model call."""
import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dcrai import paths, prompts, registry
from dcrai.llm import openchat
import dcrai.llm.retrieval_llm as llm

ROOT = Path(paths.ROOT)

# Written out on purpose: the defaults must equal the values that were hard-coded before the registry (spec 02, R3).
EXPECTED_DEFAULTS = {'DEMO_VERSION': '1.0.0',
 'LLM_PROVIDER': 'openrouter',
 'OPENROUTER_REASONING_EFFORT': 'none',
 'OPENROUTER_MODEL': 'openai/gpt-6-luna',
 'OPENROUTER_PROVIDER': 'openai',
 'OPENROUTER_DECISIONS_MODEL': 'openai/gpt-6-luna-decisions',
 'OPENROUTER_DECISIONS_PROVIDER': 'openai',
 'DECISIONS_TIMEOUT_SECONDS': 20.0,
 'DECISIONS_FOLLOWUP_MIN': 0.7,
 'FAQ_MATCH_MODEL': 'openai/gpt-6-luna',
 'FAQ_SINGLE_THRESHOLD': 0.8,
 'FAQ_MIN_THRESHOLD': 0.5,
 'FAQ_MARGIN_THRESHOLD': 0.12,
 'FAQ_MAX_CANDIDATES': 3,
 'FAQ_MATCH_TIMEOUT_SECONDS': 15.0,
 'FAQ_QUERY_PROMPT': '',
 'FAQ_INTERNAL_CANDIDATES': 20,
 'CONVERSATION_TURN_TIMEOUT_SECONDS': 45.0,
 'CONVERSATION_MODEL_MAX_ATTEMPTS': 2,
 'PROMPT_TTL': 1800,
 'INTERACTION_LOG': '1',
 'INTERACTION_LOG_DIR': 'traces/interactions',
 'RUNTIME_TRACE_DIR': 'traces/runtime',
 'FAQ_API_PORT': 8090,
 'ROOT_URL': None,
 'DCR_GRAPH_ID': '',
 'KNOWLEDGE_BUNDLE_DIR': '',
 'APP_RELEASE_COMMIT': 'local'}
SECRETS = ['FAQ_API_KEY', 'OPENROUTER_API_KEY', 'API_KEY', 'TOKEN',
           'DCR_RUNTIME_CONFIG_JSON', 'DEMO_USERNAME', 'DEMO_PASSWORD_HASH']


def clean_env(**extra):
    """An environment with no registered setting set, plus `extra`."""
    env = {k: v for k, v in os.environ.items() if k not in registry.SETTINGS}
    env.update(extra)
    return patch.dict(os.environ, env, clear=True)


class RegistryVersionTests(unittest.TestCase):
    def setUp(self):
        prompts.get.cache_clear()
        self.addCleanup(prompts.get.cache_clear)
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        env = clean_env()
        env.start()
        self.addCleanup(env.stop)

    def test_version_is_stable_and_twelve_hex(self):
        first = registry.version()
        self.assertEqual(first, registry.version())
        self.assertRegex(first, r'^[0-9a-f]{12}$')

    def test_version_changes_with_a_prompt_file(self):
        copy = self.tmp / 'prompts'
        shutil.copytree(ROOT / 'prompts', copy)
        with patch.object(paths, 'PROMPTS', copy):
            prompts.get.cache_clear()
            before = registry.version()
            target = copy / 'relevance' / 'tiers.txt'
            original = target.read_text(encoding='utf-8')
            target.write_text(original + ' extra', encoding='utf-8')
            prompts.get.cache_clear()
            self.assertNotEqual(before, registry.version())
            target.write_text(original, encoding='utf-8')
            prompts.get.cache_clear()
            self.assertEqual(before, registry.version())

    def test_version_changes_with_a_threshold_and_ignores_float_spelling(self):
        unset = registry.version()
        with patch.dict(os.environ, {'DECISIONS_FOLLOWUP_MIN': '0.6'}):
            short = registry.version()
        with patch.dict(os.environ, {'DECISIONS_FOLLOWUP_MIN': '0.60'}):
            long = registry.version()
        self.assertEqual(short, long)
        self.assertNotEqual(short, unset)

    def test_version_changes_with_a_flag_a_model_and_a_retrieval_setting(self):
        unset = registry.version()
        for name, value in [('OPENROUTER_MODEL', 'other-model'),
                            ('FAQ_QUERY_PROMPT', 'Query:')]:
            with self.subTest(name), patch.dict(os.environ, {name: value}):
                self.assertNotEqual(unset, registry.version())

    def test_version_ignores_ops_and_secrets(self):
        unset = registry.version()
        env = {'INTERACTION_LOG_DIR': '/elsewhere', 'OPENAI_API_KEY': 'sk-test-123', 'FAQ_API_PORT': '9999',
               'ROOT_URL': 'https://example.test/', 'API_KEY': 'k', 'TOKEN': 't', 'INTERACTION_LOG': '0'}
        with patch.dict(os.environ, env):
            self.assertEqual(unset, registry.version())

    def test_version_changes_with_faq_data(self):
        data = self.tmp / 'data'
        data.mkdir()
        records, meta = data / 'faq_qa_records.json', data / 'faq_embeddings_meta.json'
        records.write_text('[1]', encoding='utf-8')
        meta.write_text('{"a": 1}', encoding='utf-8')
        with patch.object(paths, 'FAQ_DATA', data):
            base = registry.version()
            for n, target in enumerate([records, meta], start=1):
                with self.subTest(target.name):
                    target.write_bytes(target.read_bytes().replace(b'1', b'2'))
                    os.utime(target, ns=(n * 10**9, n * 10**9))   # same size: force a new (mtime, size) key
                    changed = registry.version()
                    self.assertNotEqual(base, changed)
                    base = changed

    def test_missing_data_file_is_a_stable_marker_not_an_error(self):
        with patch.object(paths, 'FAQ_DATA', self.tmp / 'nowhere'):
            snap = registry.snapshot()
        self.assertEqual(snap['data'], {'faq_records': 'missing', 'faq_embeddings_meta': 'missing'})


class RegistryReadTests(unittest.TestCase):
    def setUp(self):
        env = clean_env()
        env.start()
        self.addCleanup(env.stop)

    def test_every_env_name_in_product_code_is_registered(self):
        patterns = [r'getenv\(\s*[\'"]([A-Z][A-Z0-9_]+)[\'"]', r'environ\[\s*[\'"]([A-Z][A-Z0-9_]+)[\'"]\s*\]',
                    r'environ\.get\(\s*[\'"]([A-Z][A-Z0-9_]+)[\'"]', r'_threshold\(\s*[\'"]([A-Z][A-Z0-9_]+)[\'"]',
                    r'registry\.(?:get|flag)\(\s*[\'"]([A-Z][A-Z0-9_]+)[\'"]', r'\bflag\(\s*[\'"]([A-Z][A-Z0-9_]+)[\'"]']
        files = [ROOT / 'app.py'] + sorted((ROOT / 'dcrai').rglob('*.py')) + sorted((ROOT / 'faq_search').rglob('*.py'))
        found = {}
        for path in files:
            text = path.read_text(encoding='utf-8')
            for pattern in patterns:
                for name in re.findall(pattern, text):
                    found.setdefault(name, set()).add(path.relative_to(ROOT).as_posix())
        self.assertTrue(found, 'the scan found nothing; the patterns are broken')
        missing = {n: sorted(f) for n, f in found.items() if n not in registry.SETTINGS}
        self.assertEqual(missing, {}, 'environment names read but not in dcrai/registry.py SETTINGS')

    def test_defaults_equal_previous_values(self):
        for name, expected in EXPECTED_DEFAULTS.items():
            with self.subTest(name):
                self.assertEqual(registry.get(name), expected)
                self.assertIs(type(registry.get(name)), type(expected))

    def test_table_covers_the_expected_names_and_classes(self):
        self.assertEqual(set(registry.SETTINGS), set(EXPECTED_DEFAULTS) | set(SECRETS))
        for name in SECRETS:
            self.assertEqual(registry.SETTINGS[name].cls, 'secret')
        for setting in registry.SETTINGS.values():
            self.assertIn(setting.cls, registry.VERSIONED | {'ops', 'secret'})
            self.assertTrue(setting.description)

    def test_unparsable_value_falls_back_with_a_warning(self):
        with patch.dict(os.environ, {'DECISIONS_FOLLOWUP_MIN': 'abc'}):
            with self.assertLogs('dcrai.registry', level=logging.WARNING) as logged:
                self.assertEqual(registry.get('DECISIONS_FOLLOWUP_MIN'), 0.7)
        self.assertEqual(len(logged.records), 1)
        with patch.dict(os.environ, {'FAQ_MAX_CANDIDATES': 'two'}):
            with self.assertLogs('dcrai.registry', level=logging.WARNING):
                self.assertEqual(registry.get('FAQ_MAX_CANDIDATES'), 3)

    def test_settings_are_read_at_call_time(self):
        self.assertEqual(registry.get('DECISIONS_FOLLOWUP_MIN'), 0.7)
        with patch.dict(os.environ, {'DECISIONS_FOLLOWUP_MIN': '0.8'}):
            self.assertEqual(registry.get('DECISIONS_FOLLOWUP_MIN'), 0.8)
        self.assertEqual(registry.get('DECISIONS_FOLLOWUP_MIN'), 0.7)

    def test_flags_are_true_only_for_the_string_one(self):
        setting = registry.Setting('TEST_FLAG', 'flag', False, 'flag', 'Test-only flag')
        with patch.dict(registry.SETTINGS, {'TEST_FLAG': setting}):
            for raw, expected in [('1', True), ('0', False), ('true', False), ('', False), (' 1', False)]:
                with self.subTest(raw), patch.dict(os.environ, {'TEST_FLAG': raw}):
                    self.assertIs(registry.flag('TEST_FLAG'), expected)
        with self.assertRaises(TypeError):
            registry.flag('OPENROUTER_MODEL')

    def test_unknown_name_raises_key_error(self):
        with self.assertRaises(KeyError):
            registry.get('NOPE')
        with self.assertRaises(KeyError):
            registry.flag('NOPE')

    def test_constants_have_no_environment_override(self):
        with patch.dict(os.environ, {'PROMPT_TTL': '5', 'DEMO_VERSION': '0.0.0'}):
            self.assertEqual(registry.get('PROMPT_TTL'), 1800)
            self.assertEqual(registry.get('DEMO_VERSION'), '1.0.0')

    def test_secrets_are_not_readable_through_the_registry(self):
        with patch.dict(os.environ, {'OPENROUTER_API_KEY': 'sk-test-123'}):
            with self.assertRaises(KeyError):
                registry.get('OPENROUTER_API_KEY')

    def test_followup_selector_reads_the_registered_threshold(self):
        items = [{'label': 'Fictional follow-up', 'value': '1'}]
        with patch.object(llm, '_decide', return_value={'same_0': {'type': 'noul', 'probability': .8}}):
            self.assertEqual(llm.pick_followup_decisions('', 'Fictional answer', items), '1')
            with patch.dict(os.environ, {'DECISIONS_FOLLOWUP_MIN': '0.9'}):
                self.assertIsNone(llm.pick_followup_decisions('', 'Fictional answer', items))

    def test_constants_in_modules_equal_the_registry(self):
        import dcrai.chat.retrieval_runtime as rt
        import dcrai.chat.outcome as outcome
        self.assertEqual(rt.PROMPT_TTL, registry.get('PROMPT_TTL'))
        self.assertEqual(outcome.MISSES_BEFORE_HANDOVER, 2)

    def test_matcher_settings_from_env_unchanged(self):
        self.assertEqual(openchat.Settings.from_env(), openchat.Settings())
        with patch.dict(os.environ, {'FAQ_SINGLE_THRESHOLD': '0.9', 'FAQ_MAX_CANDIDATES': '2'}):
            got = openchat.Settings.from_env()
        self.assertEqual((got.single, got.maximum), (0.9, 2))
        with patch.dict(os.environ, {'FAQ_MIN_THRESHOLD': '0.95'}):
            with self.assertRaises(openchat.MatchError):
                openchat.Settings.from_env()

    def test_retriever_query_prompt_comes_from_the_registry(self):
        text = (ROOT / 'faq_search' / 'retriever.py').read_text(encoding='utf-8')
        self.assertIn('registry.get("FAQ_QUERY_PROMPT")', text)
        self.assertNotIn('getenv("FAQ_QUERY_PROMPT"', text)

    def test_retired_experiment_settings_are_not_registered(self):
        for name in ('CONFIRM_LONE_SURVIVOR', 'RELEVANCE_TIERS', 'PANEL_FALLBACK_REWRITE',
                     'DECISIONS_ANSWERS_MIN', 'DECISIONS_TOPIC_MIN', 'CONVERSATION_V3'):
            self.assertNotIn(name, registry.SETTINGS)


    def test_describe_lists_every_setting_and_no_secret_value(self):
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'sk-test-123', 'API_KEY': 'k-456'}):
            rows = registry.describe()
        self.assertEqual([r['name'] for r in rows], list(registry.SETTINGS))
        self.assertNotIn('sk-test-123', json.dumps(rows))
        self.assertNotIn('k-456', json.dumps(rows))
        self.assertTrue(all('value' not in r for r in rows if r['cls'] == 'secret'))


class RegistrySnapshotTests(unittest.TestCase):
    def setUp(self):
        prompts.get.cache_clear()
        self.addCleanup(prompts.get.cache_clear)
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        env = clean_env()
        env.start()
        self.addCleanup(env.stop)

    def test_prompts_version_keeps_its_definition(self):
        registry_map = prompts.registry()
        expected = hashlib.sha256(json.dumps(registry_map, sort_keys=True).encode('utf-8')).hexdigest()[:12]
        self.assertEqual(prompts.version(), expected)
        snap = registry.snapshot()
        self.assertEqual(snap['prompts_version'], expected)
        self.assertEqual(snap['prompts'], registry_map)
        self.assertEqual(prompts.digest('relevance/tiers'), registry_map['relevance/tiers'])

    def test_snapshot_shape(self):
        snap = registry.snapshot()
        self.assertEqual(set(snap), {'version', 'prompts_version', 'schema', 'prompts', 'settings', 'data'})
        self.assertEqual(snap['schema'], 1)
        self.assertEqual(snap['settings']['DECISIONS_FOLLOWUP_MIN'], 0.7)
        self.assertNotIn('INTERACTION_LOG_DIR', snap['settings'])     # ops
        self.assertNotIn('OPENAI_API_KEY', snap['settings'])          # secret
        self.assertEqual(set(snap['data']), {'faq_records', 'faq_embeddings_meta'})

    def test_write_snapshot_writes_once_with_full_texts(self):
        first = registry.write_snapshot(self.tmp)
        self.assertEqual(first.name, registry.version() + '.json')
        body = json.loads(first.read_text(encoding='utf-8'))
        self.assertEqual(set(body['prompt_texts']), set(prompts.names()))
        self.assertEqual(body['prompt_texts']['relevance/tiers'], prompts.get('relevance/tiers'))
        os.utime(first, (1, 1))
        second = registry.write_snapshot(self.tmp)
        self.assertEqual(second, first)
        self.assertEqual(first.stat().st_mtime, 1)
        self.assertEqual([p.name for p in self.tmp.iterdir()], [first.name])

    def test_write_snapshot_defaults_to_the_registry_folder_of_paths(self):
        with patch.object(paths, 'REGISTRY_SNAPSHOTS', self.tmp / 'registry'):
            target = registry.write_snapshot()
        self.assertEqual(target.parent, self.tmp / 'registry')
        self.assertTrue(target.exists())

    def test_secret_value_is_in_no_snapshot(self):
        env = {'OPENAI_API_KEY': 'sk-test-123', 'API_KEY': 'k-456', 'TOKEN': 'tok-789', 'FAQ_API_KEY': 'faq-000'}
        with patch.dict(os.environ, env):
            text = json.dumps(registry.snapshot())
            written = registry.write_snapshot(self.tmp).read_text(encoding='utf-8')
        for secret in env.values():
            self.assertNotIn(secret, text)
            self.assertNotIn(secret, written)

    def test_paths_has_the_registry_folder(self):
        self.assertEqual(paths.REGISTRY_SNAPSHOTS, paths.TRACES / 'registry')


class DecisionsRequestTests(unittest.TestCase):
    def test_release_decisions_preserves_instructions_and_evidence(self):
        from dcrai.llm import provider
        from unittest.mock import Mock
        questions = [{'type': 'predicate', 'name': 'a', 'instructions': 'First question.'},
                     {'type': 'choice', 'name': 'b', 'instructions': 'Second question.',
                      'choices': [{'value': '1', 'description': 'one'}]}]
        original = json.loads(json.dumps(questions))
        response = Mock(status_code=200, json=lambda: {'answers': {
            'a': {'type': 'noul', 'noul': 0.5},
            'b': {'type': 'choice', 'choice': '1', 'confidence': 1.0, 'probabilities': {'1': 1.0}}}})
        with patch.dict(os.environ, {'OPENROUTER_API_KEY': 'fixture-key'}), \
                patch.object(provider, '_request', return_value=response) as transport:
            llm._decide('Evidence text', questions)
        body = transport.call_args.kwargs['json']
        self.assertEqual(body['state'], 'Evidence text')
        self.assertEqual(body['questions']['a']['instructions'], 'First question.')
        self.assertEqual(body['questions']['b']['instructions'], 'Second question.')
        self.assertEqual(body['questions']['b']['criteria'], {'1': 'one'})
        self.assertEqual(questions, original)
