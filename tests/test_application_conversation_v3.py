"""Application Help V3 boundaries with fictional inputs and FakeDCR only."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dcrai.application import application_runtime as app
from dcrai.chat import retrieval_runtime as rr
from dcrai.llm import retrieval_llm as llm
from tests.test_conversation_v3 import proposal
from tests import test_conversation_v3_integration as fixtures


class ApplicationConversationV3Tests(unittest.TestCase):
    def setUp(self):
        fixtures.ConversationV3IntegrationTests.setUp(self)
        self.fake.events['Form0:Email'].update(included=True, enabled=True)
        app.start(self.state)
        p = patch.object(llm, 'pick_followup_decisions', return_value={'value': 'none'})
        p.start()
        self.addCleanup(p.stop)
        self.fake.executed.clear()
        self.before = app.application_marking(self.fake.read(self.state))

    def turn(self, message='How do I apply?', raw=None, scope=None):
        data = {'message': message}
        if scope:
            data['scope'] = scope
        with patch.object(llm, '_structured', side_effect=lambda *a, **k: k['validator'](raw or proposal())) as call:
            result = app.ask(self.state, data)
        call.assert_called_once()
        self.assertEqual(self.before, app.application_marking(self.fake.read(self.state)))
        return result, call

    def clarify(self):
        rr.conversation_state(self.state).record_answer('Evidence?', 'Use medical records and a personal statement.')
        result, _ = self.turn('Does it have to be recent?', proposal(
            intent='follow_up', search_behavior='clarify', resolved_question=None,
            context_references=['turn_0'], clarification='Which document?',
            clarification_options=['medical records', 'personal statement'],
            clarification_queries=['How recent must medical records be?',
                                   'How recent must a personal statement be?'],
            thread_update={'topic': None, 'subject': None, 'qualifiers': [],
                           'unresolved_aspects': ['document reference']}))
        return result

    def test_panel_turn_traces_without_changing_form_marking(self):
        from dcrai.observability import interaction_log as ilog
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(ilog, 'DIRECTORY', directory), patch.object(ilog, 'ENABLED', True), \
                patch.object(llm, '_structured', side_effect=lambda *a, **k: k['validator'](proposal())):
            ilog.start(self.state, '1', '2', interface='panel')
            self.state['interaction']['shown'] = {}
            result = app.ask(self.state, {'message': 'How do I apply?'})
            path = Path(directory) / (self.state['interaction']['id'] + '.jsonl')
            lines = [json.loads(line) for line in path.read_text().splitlines()]
        turns = [line for line in lines if line['kind'] == 'turn']
        self.assertEqual(len(turns), 1)
        self.assertEqual(turns[0]['interface'], 'panel')
        self.assertEqual(turns[0]['message'], 'How do I apply?')
        self.assertEqual(result['field']['id'], 'Form0:Email')
        self.assertEqual(self.before, app.application_marking(self.fake.read(self.state)))

    def test_question_interpreted_once_and_form_state_retained(self):
        result, call = self.turn()
        self.assertTrue(result.get('answered'))
        self.assertIn(('FAQ_Triage', '1'), self.fake.executed)
        context = call.call_args.args[2]['context']
        self.assertIn('field', context)
        self.assertEqual(context['field']['question'], 'Your email?')
        self.assertEqual(result['field']['id'], 'Form0:Email')

    def test_clarification_click_uses_actual_server_option_without_model(self):
        first = self.clarify()
        self.assertEqual(first['status'], 'faq_reference_clarify')
        with patch.object(llm, '_structured', side_effect=AssertionError('Click reinterpreted')):
            result = app.confirm(self.state, {'match_id': first['match_id'], 'candidate_key': '1'})
        self.assertEqual(result['searched_for'], 'How recent must a personal statement be?')
        self.assertEqual(self.before, app.application_marking(self.fake.read(self.state)))
        self.assertIsNone(rr.conversation_state(self.state).pending_clarification)

    def test_typed_clarification_reply_uses_one_call_and_actual_prompt(self):
        self.clarify()
        result, call = self.turn('personal statement', proposal(
            intent='clarification_reply', search_behavior='no_search', resolved_question=None,
            context_references=['prompt'], prompt_reply_value='1'))
        self.assertTrue(result.get('answered'))
        self.assertEqual(result['searched_for'], 'How recent must a personal statement be?')
        self.assertEqual(call.call_args.args[2]['context']['prompt']['choices'][1]['value'], '1')

    def test_stale_ticket_and_unknown_option_never_search(self):
        first = self.clarify()
        before = list(self.fake.executed)
        for ticket, value in [('old', '1'), (first['match_id'], 'other')]:
            with self.subTest(ticket=ticket, value=value), self.assertRaises(app.ApplicationError):
                app.confirm(self.state, {'match_id': ticket, 'candidate_key': value})
        self.assertEqual(self.fake.executed, before)

    def test_interpreter_unavailable_does_not_change_form_or_search(self):
        with patch.object(llm, '_structured', side_effect=llm.LLMError('Private text')):
            result = app.ask(self.state, {'message': 'Which documentation?'})
        self.assertEqual(result['status'], 'faq_unavailable')
        self.assertEqual(self.before, app.application_marking(self.fake.read(self.state)))
        self.assertEqual(self.fake.executed, [])
        self.assertNotIn('Private', result['response'])

    def test_out_of_scope_followup_preserves_active_task(self):
        self.turn()
        before = dict(rr.conversation_state(self.state).active_thread)
        result, _ = self.turn('What medical treatment should I take?', proposal(
            intent='follow_up', scope='out_of_scope', search_behavior='no_search', resolved_question=None))
        self.assertEqual(result['status'], 'faq_out_of_scope')
        self.assertEqual(rr.conversation_state(self.state).active_thread, before)

    def test_field_question_remains_a_question_without_writing_inferred_facts(self):
        result, _ = self.turn('What is this email field for?', scope='field')
        self.assertTrue(result.get('answered'))
        self.assertEqual(self.fake.events['Form0:Email']['value'], '')

    def test_end_uses_existing_notice_shape_and_preserves_application(self):
        result, _ = self.turn('Thanks, that is all.', proposal(
            intent='end_conversation', search_behavior='no_search', resolved_question=None))
        self.assertEqual(result['status'], 'faq_none')
        self.assertTrue(result['conversation_ended'])
        self.assertTrue(result['response'])
        self.assertEqual(result['field']['id'], 'Form0:Email')

    def test_new_question_while_faq_offer_is_visible_uses_actual_id_prompt(self):
        self.state['application_match']=dict(id='old-offer',kind='offer',candidates=[
            dict(id='FAQ_P05',question='Should I include a personal statement?')])
        result,call=self.turn('How do I apply?')
        self.assertTrue(result.get('answered'))
        prompt=call.call_args.args[2]['context']['prompt']
        self.assertEqual(prompt['choices'][0]['value'],'FAQ_P05')
        self.assertEqual(prompt['choices'][-1]['value'],'none')

    def test_typed_rejection_of_actual_faq_offer_is_interpreted_once(self):
        self.state['application_match']=dict(id='old-offer',kind='offer',candidates=[
            dict(id='FAQ_P05',question='Should I include a personal statement?')])
        result,_=self.turn('None of these',proposal(intent='clarification_reply',
            search_behavior='no_search',resolved_question=None,context_references=['prompt'],prompt_reply_value='none'))
        self.assertEqual(result['status'],'faq_none')
        self.assertNotIn('application_match',self.state)
