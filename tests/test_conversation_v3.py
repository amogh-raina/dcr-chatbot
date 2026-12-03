"""Contract/state regressions only; these do not establish live language quality."""
import copy
import unittest
from unittest.mock import patch

from dcrai.chat.conversation import ConversationState, interpret_turn_v3
from dcrai.llm.retrieval_llm import LLMError


def proposal(**changes):
    result = {'correction_scope': None, 'intent': 'new_question', 'scope': 'in_scope', 'search_behavior': 'search_original',
              'resolved_question': 'How do I apply?', 'context_references': ['current_message'],
              'clarification': None, 'clarification_options': [], 'clarification_queries': [],
              'prompt_reply_value': None, 'language': 'en',
              'thread_update': {'topic': None, 'subject': None, 'qualifiers': [], 'unresolved_aspects': []}}
    result.update(changes)
    return result


class ConversationV3Tests(unittest.TestCase):
    def interpret(self, message='How do I apply?', state=None, raw=None, **kwargs):
        with patch('dcrai.llm.conversation_llm.retrieval_llm._structured',
                   side_effect=lambda *a, **k: k['validator'](copy.deepcopy(raw or proposal()))) as call:
            result = interpret_turn_v3(message, state or ConversationState(), **kwargs)
        call.assert_called_once()
        return result

    def test_standalone_search_is_original_and_interpret_does_not_commit(self):
        state = ConversationState()
        result = self.interpret('How can I apply?', state, proposal(resolved_question='Changed meaning'))
        self.assertEqual(result['resolved_question'], 'How can I apply?')
        self.assertEqual(result['schema_version'], 'conversation.v3.1')
        self.assertEqual(state.turns, [])

    def test_prompt_reply_value_restricted_to_actual_prompt(self):
        raw = proposal(intent='clarification_reply', search_behavior='no_search',
                       resolved_question=None, prompt_reply_value='yes')
        prompt = {'kind': 'confirm', 'text': 'Search?', 'choices': [{'value': 'yes', 'label': 'Yes'}]}
        self.assertEqual(self.interpret('yes', raw=raw, prompt=prompt)['prompt_reply_value'], 'yes')
        with self.assertRaises(LLMError):
            self.interpret('yes', raw=raw)
        with self.assertRaises(LLMError):
            self.interpret('yes', raw=dict(raw, intent='correction'), prompt=prompt)

    def test_clarification_choice_stores_its_standalone_query(self):
        raw = proposal(intent='follow_up', search_behavior='clarify', resolved_question=None,
                       clarification='Which document?', clarification_options=['medical records'],
                       clarification_queries=['How recent must medical records be?'],
                       thread_update={'topic': None, 'subject': None, 'qualifiers': [],
                                      'unresolved_aspects': ['document reference']})
        state = ConversationState()
        state.record_answer('Which?', 'A personal statement and medical records.')
        result = self.interpret('How recent?', state, raw)
        state.apply_interpretation_v3('How recent?', result)
        self.assertEqual(state.pending_clarification['queries']['medical records'],
                         'How recent must medical records be?')
        state.record_selection('medical records', '0', 'p1')
        self.assertEqual(state.turns[-1]['role'], 'selection')
        self.assertEqual(state.turns[-1]['prompt_id'], 'p1')

    def test_correction_preserves_unanswered_intent_and_updates_subject(self):
        state = ConversationState()
        state.active_thread = {'subject': 'medical records', 'resolved_question': 'How recent are records?'}
        state.set_pending_clarification('Contents or recency?', [])
        state.pending_clarification['unresolved_aspects'] = ['contents or recency']
        raw = proposal(intent='correction', search_behavior='search_resolved',
                       context_references=['pending_clarification'],
                       resolved_question='How recent is a personal statement?',
                       thread_update={'topic': None, 'subject': 'personal statement',
                                      'qualifiers': [], 'unresolved_aspects': []})
        result = self.interpret('I meant a personal statement', state, raw)
        self.assertEqual(result['search_behavior'], 'clarify')
        self.assertIsNone(result['resolved_question'])
        state.apply_interpretation_v3('I meant a personal statement', result)
        self.assertEqual(state.active_thread['subject'], 'personal statement')
        self.assertNotIn('resolved_question', state.active_thread)
        self.assertEqual(state.pending_clarification['unresolved_aspects'], ['contents or recency'])

    def test_topic_switch_archives_bounded_topics_and_drops_unrelated_task(self):
        state = ConversationState()
        for i in range(8):
            state.active_thread = {'topic': f'Topic {i}', 'subject': 'old', 'resolved_question': 'Old question?'}
            result = self.interpret('How do I apply?', state)
            state.apply_interpretation_v3('How do I apply?', result)
            self.assertNotIn('subject', state.active_thread)
        self.assertEqual(len(state.recent_topics), 4)
        self.assertEqual(len(state.turns), 8)
        self.assertEqual(state.context_v3()['recent_topics'][-1]['topic'], 'Topic 7')
        state.clear()
        self.assertEqual(state.recent_topics, [])

    def test_context_references_and_cross_field_contract_fail_closed(self):
        invalid = [proposal(context_references=['unknown']), proposal(scope='out_of_scope'),
                   proposal(search_behavior='clarify'), proposal(intent='end_conversation'),
                   proposal(search_behavior='search_resolved', context_references=[]),
                   proposal(clarification_options=['records'], clarification_queries=[])]
        for raw in invalid:
            with self.subTest(raw=raw), self.assertRaises(LLMError):
                self.interpret(raw=raw)

    def test_recent_topic_and_visible_field_references(self):
        state = ConversationState(recent_topics=[{'topic': 'medical records'}])
        raw = proposal(intent='follow_up', search_behavior='search_resolved',
                       resolved_question='How recent must medical records be?',
                       context_references=['topic_0', 'field'])
        result = self.interpret('Back to records, how recent?', state, raw,
                                field_context={'event_id': 'Form4:Documentation'})
        self.assertEqual(result['context_references'], ['topic_0', 'field'])

    def test_unavailable_ungrounded_choices_are_not_displayed(self):
        raw = proposal(search_behavior='clarify', resolved_question=None,
                       clarification='Which document?', clarification_options=['imaginary attachment'],
                       clarification_queries=['Is an imaginary attachment required?'])
        result = self.interpret(raw=raw)
        self.assertEqual(result['clarification_options'], [])
        self.assertEqual(result['clarification_queries'], {})

    def test_state_is_bounded_and_clearable(self):
        state = ConversationState()
        for i in range(12):
            state.record_user(f'Question {i}')
        state.set_pending_clarification('Which?', ['A', 'B'])
        self.assertEqual(len(state.turns), 8)
        self.assertEqual(state.turns[0]['text'], 'Question 4')
        state.clear()
        self.assertEqual(state.turns, [])
        self.assertIsNone(state.pending_clarification)

    def test_inputs_are_bounded_without_mutating_caller_prompt(self):
        prompt = {'kind': 'confirm', 'text': 'T' * 5000,
                  'choices': [{'value': '1', 'label': 'L' * 500}]}
        before = copy.deepcopy(prompt)
        with patch('dcrai.llm.conversation_llm.retrieval_llm._structured', return_value=proposal()) as call:
            interpret_turn_v3('Q' * 3000, ConversationState(), prompt=prompt, scope_policy='S' * 8000)
        payload = call.call_args.args[2]
        self.assertEqual(len(payload['message']), 2000)
        self.assertEqual(len(payload['context']['scope_policy']), 6000)
        self.assertEqual(prompt, before)


class StableContextReferenceTests(unittest.TestCase):
    def test_retained_turn_ids_do_not_shift_when_old_turns_are_evicted(self):
        state = ConversationState()
        for i in range(8):
            state.record_user(f'Question {i}')
        retained_id = state.turns[-1]['reference_id']
        state.record_user('Question 8')
        self.assertEqual(state.turns[-2]['reference_id'], retained_id)
        raw = proposal(intent='follow_up', search_behavior='search_resolved',
                       resolved_question='What about Question 7?', context_references=[retained_id])
        with patch('dcrai.llm.conversation_llm.retrieval_llm._structured', return_value=raw) as call:
            result = interpret_turn_v3('What about that?', state)
        ids = call.call_args.args[3]['properties']['context_references']['items']['enum']
        self.assertIn('turn_8', ids)
        self.assertNotIn('turn_0', ids)
        self.assertEqual(result['context_references'], ['turn_7'])
        self.assertEqual(call.call_args.kwargs['max_attempts'], 2)

    def test_archived_topic_ids_do_not_shift_when_topic_list_is_bounded(self):
        state = ConversationState()
        for i in range(8):
            state.active_thread = {'topic': f'Topic {i}'}
            result = dict(proposal(), schema_version='conversation.v3')
            state.apply_interpretation_v3('How do I apply?', result)
        self.assertEqual([t['reference_id'] for t in state.recent_topics],
                         ['topic_4', 'topic_5', 'topic_6', 'topic_7'])
        raw = proposal(intent='follow_up', search_behavior='search_resolved',
                       resolved_question='What about Topic 6?', context_references=['topic_6'])
        with patch('dcrai.llm.conversation_llm.retrieval_llm._structured', return_value=raw):
            result = interpret_turn_v3('Back to that topic?', state)
        self.assertEqual(result['context_references'], ['topic_6'])
