"""State/contract checks only; live language behavior is evaluated separately."""
import copy
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from dcrai.chat import conversation
from dcrai.chat import conversation_runtime
from dcrai import reliability
from dcrai.llm import conversation_llm, openchat, retrieval_llm
from tests.test_conversation_v3 import proposal


def reliable_proposal(**changes):
    return dict(proposal(**changes), correction_scope=changes.get('correction_scope'))


class ConversationReliabilityTests(unittest.TestCase):
    @staticmethod
    def pending_state():
        state = conversation.ConversationState()
        state.active_thread = {'topic': 'medical records', 'subject': 'medical records',
                               'resolved_question': 'How recent must medical records be?',
                               'unresolved_aspects': ['contents or recency']}
        state.set_pending_clarification('Contents or recency?')
        state.pending_clarification['unresolved_aspects'] = ['contents or recency']
        return state

    def interpret(self, message, state, raw):
        def structured(*args, **kwargs):
            return kwargs['validator'](copy.deepcopy(raw)) if 'validator' in kwargs else copy.deepcopy(raw)
        with patch.object(retrieval_llm, '_structured', side_effect=structured) as call:
            result = conversation.interpret_turn_v3(message, state)
        return result, call

    def test_complete_explicit_correction_replaces_unanswered_request(self):
        state = self.pending_state()
        before = copy.deepcopy(state)
        message = 'Correction: how recent must a personal statement be?'
        raw = reliable_proposal(intent='correction', correction_scope='complete_request',
                                resolved_question='A discarded model rewrite',
                                thread_update={'topic': 'medical records', 'subject': 'personal statement',
                                               'qualifiers': [], 'unresolved_aspects': ['contents or recency']})
        result, _ = self.interpret(message, state, raw)
        self.assertEqual(state, before)
        self.assertEqual(result['schema_version'], 'conversation.v3.1')
        self.assertEqual(result['resolved_question'], message)
        self.assertEqual(result['thread_update']['unresolved_aspects'], [])
        self.assertIsNone(result['thread_update']['topic'])
        state.apply_interpretation_v3(message, result)
        self.assertIsNone(state.pending_clarification)
        self.assertNotIn('topic', state.active_thread)
        self.assertEqual(state.active_thread['subject'], 'personal statement')
        self.assertEqual(state.active_thread['resolved_question'], message)

    def test_subject_only_correction_cannot_choose_unresolved_aspect(self):
        for scope in ('subject_only', None):
            with self.subTest(scope=scope):
                state = self.pending_state()
                raw = reliable_proposal(intent='correction', correction_scope=scope,
                                        search_behavior='search_resolved',
                                        resolved_question='How recent must a personal statement be?',
                                        context_references=['pending_clarification'],
                                        thread_update={'topic': None, 'subject': 'personal statement',
                                                       'qualifiers': [], 'unresolved_aspects': []})
                result, _ = self.interpret('I meant a personal statement.', state, raw)
                self.assertEqual(result['search_behavior'], 'clarify')
                self.assertIsNone(result['resolved_question'])
                state.apply_interpretation_v3('I meant a personal statement.', result)
                self.assertEqual(state.pending_clarification['unresolved_aspects'], ['contents or recency'])

    def test_danish_replacement_and_fragment_keep_distinct_pending_state(self):
        state = self.pending_state()
        message = 'Jeg vil erstatte spørgsmålet: hvor gammel må en speciallægeerklæring være?'
        raw = reliable_proposal(intent='correction', correction_scope='complete_request', language='da',
                                thread_update={'topic': None, 'subject': 'speciallægeerklæring',
                                               'qualifiers': [], 'unresolved_aspects': []})
        result, _ = self.interpret(message, state, raw)
        state.apply_interpretation_v3(message, result)
        self.assertEqual(result['resolved_question'], message)
        self.assertIsNone(state.pending_clarification)
        self.assertEqual(state.active_thread['unresolved_aspects'], [])

        state = self.pending_state()
        fragment = 'Jeg mente en speciallægeerklæring.'
        raw = reliable_proposal(intent='correction', correction_scope='subject_only', language='da',
                                search_behavior='search_resolved', resolved_question='Hvor gammel?',
                                context_references=['pending_clarification'],
                                thread_update={'topic': None, 'subject': 'speciallægeerklæring',
                                               'qualifiers': [], 'unresolved_aspects': []})
        result, _ = self.interpret(fragment, state, raw)
        state.apply_interpretation_v3(fragment, result)
        self.assertEqual(result['search_behavior'], 'clarify')
        self.assertEqual(state.pending_clarification['unresolved_aspects'], ['contents or recency'])

    def test_complete_request_cannot_be_an_inherited_rewrite(self):
        cases = [
            dict(search_behavior='search_resolved', context_references=['current_message']),
            dict(context_references=['pending_clarification']),
            dict(scope='uncertain'),
            dict(intent='new_question'),
        ]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(retrieval_llm.LLMError):
                raw = reliable_proposal(intent='correction', correction_scope='complete_request')
                raw.update(changes)
                self.interpret('I meant records.', self.pending_state(), raw)

    def test_semantic_failure_and_retry_share_one_structured_stage(self):
        invalid = reliable_proposal(correction_scope='complete_request')  # Not a correction.
        valid = reliable_proposal()
        responses = [SimpleNamespace(status='completed', output_text=json.dumps(raw)) for raw in (invalid, valid)]
        client = SimpleNamespace(responses=SimpleNamespace(create=Mock(side_effect=responses)))
        result = conversation_llm.interpret_v3('How do I apply?', {}, client=client,
                                              settings=openchat.Settings(timeout=15))
        self.assertEqual(result['schema_version'], 'conversation.v3.1')
        self.assertEqual(client.responses.create.call_count, 2)
        self.assertIsNone(result['correction_scope'])

    def test_in_scope_question_no_search_retries_within_structured_stage(self):
        for intent in ('new_question', 'follow_up', 'correction', 'topic_switch'):
            with self.subTest(intent=intent):
                invalid = reliable_proposal(intent=intent, search_behavior='no_search',
                                            resolved_question=None)
                valid = reliable_proposal(intent=intent)
                responses = [SimpleNamespace(status='completed', output_text=json.dumps(raw))
                             for raw in (invalid, valid)]
                client = SimpleNamespace(responses=SimpleNamespace(create=Mock(side_effect=responses)))
                result = conversation_llm.interpret_v3('What about the process?', {}, client=client,
                                                      settings=openchat.Settings(timeout=15))
                self.assertEqual(result['search_behavior'], 'search_original')
                self.assertEqual(client.responses.create.call_count, 2)

    def test_no_search_remains_valid_for_non_question_and_prompt_reply(self):
        cases = [
            (reliable_proposal(intent='other', search_behavior='no_search', resolved_question=None), {}),
            (reliable_proposal(intent='handover_request', search_behavior='no_search', resolved_question=None), {}),
            (reliable_proposal(intent='end_conversation', search_behavior='no_search', resolved_question=None), {}),
            (reliable_proposal(intent='topic_switch', scope='out_of_scope', search_behavior='no_search',
                               resolved_question=None), {}),
            (reliable_proposal(intent='clarification_reply', search_behavior='no_search', resolved_question=None,
                               context_references=['prompt'], prompt_reply_value='yes'),
             {'prompt': {'choices': [{'value': 'yes'}]}}),
        ]
        for raw, context in cases:
            with self.subTest(intent=raw['intent']):
                identifiers = ['current_message'] + (['prompt'] if context else [])
                result = conversation_llm._validate_v3(raw, 'Message', context, identifiers,
                                                        ['yes'] if context else [])
                self.assertEqual(result['search_behavior'], 'no_search')

    def test_expired_result_cannot_overwrite_context_or_diagnostics(self):
        context = self.pending_state()
        before = copy.deepcopy(context)
        state = {'turn': 2, 'conversation_interpretation': {'status': 'previous'}}
        with reliability.TurnDeadline(state, timeout=1, reserve=0) as deadline:
            def late_result(*args, **kwargs):
                deadline.cancel('model_result')
                return dict(reliable_proposal(), schema_version='conversation.v3.1')
            with patch('dcrai.chat.retrieval_runtime.conversation_state', return_value=context), \
                    patch('dcrai.chat.retrieval_runtime.scope_text', return_value='scope'), \
                    patch.object(conversation, 'interpret_turn_v3', side_effect=late_result), \
                    self.assertRaises(reliability.DeadlineExceeded):
                conversation_runtime.interpret(state, {}, 'A new question')
        self.assertEqual(context, before)
        self.assertEqual(state['conversation_interpretation'], {'status': 'previous'})


if __name__ == '__main__':
    unittest.main()
