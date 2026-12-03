"""V3 host transport/boundary checks; live quality is evaluated separately."""
import copy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from dcrai import paths, registry
from dcrai.chat import retrieval_runtime as runtime
from dcrai.dcr.choices import StateError
from dcrai.llm.retrieval_llm import LLMError, relevance_tiers as real_relevance_tiers
from faq_search import contract


class RetrievalV3Tests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        self.version, self.records = contract.load_catalogue()
        metadata = json.loads((paths.FAQ_DATA / 'faq_embeddings_meta.json').read_text())
        self.count = registry.get('FAQ_INTERNAL_CANDIDATES')
        self.ids = list(self.records)[:self.count]
        results = [SimpleNamespace(id=identifier, score=0.9 - i / 100) for i, identifier in enumerate(self.ids)]
        self.body = contract.build_candidates(results, self.records, metadata, self.count)
        self.before = {'events': [{'id': 'FAQ_UserQuestion', 'enabled': True}]}
        self.after = {'events': [{'id': 'FAQ_RetrievalOk', 'executed': True,
                                  'value': json.dumps(json.dumps(self.body))}]}
        self.refresh = patch.object(runtime, 'refresh', side_effect=[self.before, self.after]).start()
        self.execute = patch.object(runtime, 'execute').start()
        self.check = patch.object(runtime.llm, 'relevance_tiers',
                                  return_value={'answers': [self.ids[7]], 'related': [self.ids[1]]}).start()

    def test_full_pool_reaches_single_checker_and_only_checked_answer_is_direct(self):
        state = {}
        status, candidates, _ = runtime.search(state, 'Synthetic standalone question', judge='Interpreted question')
        self.assertEqual(status, 'found')
        self.execute.assert_called_once_with(state, 'FAQ_UserQuestion',
            contract.encode_query('Synthetic standalone question', self.count), '')
        self.check.assert_called_once()
        question, checked = self.check.call_args.args
        self.assertEqual(question, 'Interpreted question')
        self.assertEqual([row['id'] for row in checked], self.ids)
        for row in checked:
            self.assertEqual(row['answer'], self.records[row['id']]['answer_text'])
            self.assertEqual(row['citation'], self.records[row['id']]['citation'])
        self.assertEqual(candidates[0]['id'], self.ids[7])
        self.assertEqual(candidates[0]['tier'], 'answers')
        self.assertEqual(candidates[1]['tier'], 'related')
        self.assertEqual(state['last_search']['decision'], 'single_match')
        self.assertEqual(state['last_search']['retrieved'], self.ids)

    def test_invalid_version_is_unavailable_without_checker(self):
        for key in ('contract_version', 'catalogue_version', 'index_version'):
            with self.subTest(key=key):
                payload = copy.deepcopy(self.body)
                payload[key] = 'mismatched'
                after = {'events': [{'id': 'FAQ_RetrievalOk', 'executed': True, 'value': json.dumps(payload)}]}
                self.refresh.side_effect = [self.before, after]
                with self.assertLogs(runtime.log, level='WARNING'):
                    status, candidates, text = runtime.search({}, 'Synthetic question')
                self.assertEqual((status, candidates), ('unavailable', []))
                self.assertTrue(text)
                self.check.assert_not_called()

    def test_checker_failure_is_distinct_unavailable(self):
        self.check.side_effect = LLMError('Fictional service failure')
        with self.assertLogs(runtime.log, level='WARNING'):
            status, candidates, text = runtime.search({}, 'Synthetic question')
        self.assertEqual((status, candidates), ('unavailable', []))
        self.assertIn('answer check', text.lower())
        self.check.assert_called_once()

    def test_dcr_disabled_input_never_executes_or_checks(self):
        self.refresh.side_effect = [{'events': [{'id': 'FAQ_UserQuestion', 'enabled': False}]}]
        with self.assertRaises(StateError):
            runtime.search({}, 'Synthetic question')
        self.execute.assert_not_called()
        self.check.assert_not_called()

    def test_no_answer_is_distinct_from_transport_failure(self):
        self.check.return_value = {'answers': [], 'related': []}
        status, candidates, _ = runtime.search({}, 'Synthetic unsupported question')
        self.assertEqual((status, candidates), ('no_match', []))
        self.check.assert_called_once()

    def test_malformed_checker_output_is_unavailable_rather_than_no_coverage(self):
        for raw in ([], {'answers': [], 'related': []},
                    {'answers': 'FAQ_01', 'related': [], 'reason': 'invalid'},
                    {'answers': ['invented'], 'related': [], 'reason': 'invalid'}):
            self.refresh.side_effect=[self.before,self.after]
            with self.subTest(raw=raw), patch.object(runtime.llm, '_structured', return_value=raw), \
                    patch.object(runtime.llm, 'relevance_tiers', wraps=real_relevance_tiers):
                with self.assertLogs(runtime.log, level='WARNING'):
                    status,candidates,text=runtime.search({},'Synthetic question')
                self.assertEqual((status,candidates),('unavailable',[]))
                self.assertIn('answer check',text.lower())


if __name__ == '__main__':
    unittest.main()
