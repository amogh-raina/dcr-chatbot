"""Shared V3 runtime contract against FakeDCR; live behavior is evaluated separately."""
import unittest
import json
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from dcrai import registry
from faq_search.contract import load_catalogue, encode_query
from unittest.mock import patch

from dcrai.chat import conversation_runtime as cv3
from dcrai.chat import retrieval_runtime as rr
from dcrai.llm import retrieval_llm as llm
from tests.test_conversation_v3 import proposal
from tests.test_retrieval_runtime import FakeDCR


class ConversationV3IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeDCR()
        _, records = load_catalogue()
        self.fake.mock_catalogue(self)
        self.fake.api = [SimpleNamespace(**records['FAQ_P05'], score=0.9)]
        self.state = {'graph_id': 1, 'simulation_id': 2}
        patches = [patch.object(rr.repo, 'get_raw_events', side_effect=self.fake.read),
                   patch.object(rr.repo, 'execute_raw_event', side_effect=self.fake.execute),
                   patch.object(llm, 'relevance_tiers', side_effect=lambda m, c, **kw:
                                {'answers': [x['id'] for x in c], 'related': []})]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        rr.initialize(self.state, self.fake.read(self.state))
        self.fake.executed.clear()

    def run_turn(self, message='How do I apply?', raw=None):
        with patch.object(llm, '_structured', side_effect=lambda *a, **k: k['validator'](raw or proposal())) as call:
            result = cv3.handle(self.state, self.fake.read(self.state), message, rr.current(self.state))
        call.assert_called_once()
        return result

    def clarification(self):
        rr.conversation_state(self.state).record_answer('Evidence?', 'Use medical records and a personal statement.')
        return self.run_turn('Does it have to be recent?', proposal(
            intent='follow_up', search_behavior='clarify', resolved_question=None,
            context_references=['turn_0'], clarification='Which document?',
            clarification_options=['medical records', 'personal statement'],
            clarification_queries=['How recent must medical records be?',
                                   'How recent must a personal statement be?'],
            thread_update={'topic': None, 'subject': None, 'qualifiers': [],
                           'unresolved_aspects': ['document reference']}))

    def test_chat_turn_traces_current_contract_and_dcr_execution(self):
        from dcrai.observability import interaction_log as ilog
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(ilog, 'DIRECTORY', directory), patch.object(ilog, 'ENABLED', True), \
                patch.object(llm, '_structured', side_effect=lambda *a, **k: k['validator'](proposal())):
            ilog.start(self.state, '1', '2', interface='chat')
            result = rr.handle(self.state, {'message': 'How do I apply?'})
            path = Path(directory) / (self.state['interaction']['id'] + '.jsonl')
            lines = [json.loads(line) for line in path.read_text().splitlines()]
        turns = [line for line in lines if line['kind'] == 'turn']
        self.assertEqual(result['status'], 'answer')
        self.assertEqual(len(turns), 1)
        self.assertEqual(turns[0]['interface'], 'chat')
        self.assertEqual(turns[0]['message'], 'How do I apply?')
        self.assertIn(('FAQ_Triage', '1'), self.fake.executed)
        self.assertIn(('FAQ_UserQuestion', encode_query('How do I apply?', registry.get('FAQ_INTERNAL_CANDIDATES'))), self.fake.executed)

    def test_question_uses_one_interpreter_and_dcr_admission(self):
        result = self.run_turn()
        self.assertEqual(result['status'], 'answer')
        self.assertIn(('FAQ_Triage', '1'), self.fake.executed)
        self.assertIn(('FAQ_UserQuestion', encode_query('How do I apply?', registry.get('FAQ_INTERNAL_CANDIDATES'))), self.fake.executed)
        self.assertEqual(self.state['conversation_v3'].turns[-1]['role'], 'assistant')

    def test_unavailable_never_routes_or_changes_pending_context(self):
        state = rr.conversation_state(self.state)
        state.set_pending_clarification('Which?', ['records'])
        with patch.object(llm, '_structured', side_effect=llm.LLMError('Private provider details')) as call:
            result = cv3.handle(self.state, self.fake.read(self.state), 'records', None)
        call.assert_called_once()
        self.assertEqual(result['status'], 'unavailable')
        self.assertNotIn('Private', result['response'])
        self.assertEqual(state.pending_clarification['question'], 'Which?')
        self.assertEqual(self.fake.executed, [])

    def test_disabled_triage_is_never_executed(self):
        self.fake.events['FAQ_Triage']['enabled'] = False
        with self.assertRaises(rr.StateError):
            self.run_turn()
        self.assertEqual(self.fake.executed, [])

    def test_enabled_question_still_required_after_gate(self):
        original = self.fake.execute
        def refuse_input(state, eid, value, comment='', **kwargs):
            result = original(state, eid, value, comment, **kwargs)
            self.fake.events['FAQ_UserQuestion']['enabled'] = False
            return result
        with patch.object(rr.repo, 'execute_raw_event', side_effect=refuse_input):
            with self.assertRaisesRegex(rr.StateError, 'did not admit'):
                self.run_turn()
        self.assertNotIn('FAQ_UserQuestion', [eid for eid, _ in self.fake.executed])

    def test_clarification_click_uses_server_query_without_model_call(self):
        first = self.clarification()
        self.assertEqual(first['status'], 'reference_clarify')
        self.assertNotIn('FAQ_UserQuestion', [eid for eid, _ in self.fake.executed])
        prompt = rr.current(self.state)
        with patch.object(llm, '_structured', side_effect=AssertionError('Click reinterpreted')):
            result = cv3.select_clarification(self.state, self.fake.read(self.state), prompt, '1')
        self.assertEqual(result['searched_for'], 'How recent must a personal statement be?')
        context = rr.conversation_state(self.state)
        self.assertIsNone(context.pending_clarification)
        self.assertEqual(context.active_thread['resolved_question'], 'How recent must a personal statement be?')
        self.assertTrue(any(turn['role'] == 'selection' for turn in context.turns))

    def test_stale_clarification_cannot_search(self):
        self.clarification()
        prompt = dict(rr.current(self.state))
        self.state['retrieval_prompt']['created'] = time.monotonic() - rr.PROMPT_TTL - 1
        before = list(self.fake.executed)
        with self.assertRaisesRegex(rr.StateError, 'expired'):
            cv3.select_clarification(self.state, self.fake.read(self.state), prompt, '0')
        self.assertEqual(self.fake.executed, before)

    def test_typed_reply_matches_current_prompt_in_one_interpretation(self):
        self.clarification()
        result = self.run_turn('personal statement', proposal(
            intent='clarification_reply', search_behavior='no_search', resolved_question=None,
            context_references=['prompt'], prompt_reply_value='1'))
        self.assertEqual(result['searched_for'], 'How recent must a personal statement be?')

    def test_new_question_does_not_choose_an_old_prompt(self):
        self.clarification()
        result = self.run_turn('How do I apply?')
        self.assertEqual(result['status'], 'answer')
        self.assertIn(('FAQ_UserQuestion', encode_query('How do I apply?', registry.get('FAQ_INTERNAL_CANDIDATES'))), self.fake.executed)

    def test_out_of_scope_is_admitted_to_dcr_outcome_without_search(self):
        result = self.run_turn('Tell me about unrelated tax forms', proposal(
            scope='out_of_scope', search_behavior='no_search', resolved_question=None))
        self.assertEqual(result['status'], 'out_of_scope')
        self.assertIn(('FAQ_Triage', '5'), self.fake.executed)
        self.assertNotIn('FAQ_UserQuestion', [eid for eid, _ in self.fake.executed])

    def test_danish_clarification_preserves_supplied_wording(self):
        result = self.run_turn('Hvad med det?', proposal(
            intent='follow_up', search_behavior='clarify', resolved_question=None,
            clarification='Hvilket dokument mener du?', language='da'))
        self.assertEqual(result['response'], 'Hvilket dokument mener du?')
        self.assertEqual(self.state['conversation_language'], 'da')
