"""Offline checks of the narrow Phase 2 live driver."""
import json
from pathlib import Path
import tempfile
import unittest

from evals.support.phase2_live import classify, run_case, save_progress, validate_setup, visible_details


class Response:
    def __init__(self, data, status=200):
        self.data = data
        self.status_code = status

    def json(self):
        return self.data


class Session:
    def __init__(self, response):
        self.headers = {}
        self.calls = []
        self.response = response

    def post(self, url, json, timeout, headers=None):
        self.calls.append((url, json))
        return Response({'status': 'welcome'}) if len(self.calls) == 1 else self.response


class SequenceSession:
    def __init__(self, responses):
        self.headers = {}
        self.calls = []
        self.responses = iter(responses)

    def post(self, url, json, timeout, headers=None):
        self.calls.append((url, json))
        return next(self.responses)


class LiveDriverTests(unittest.TestCase):
    def test_chat_setup_confirms_only_an_explicitly_offered_scope_option(self):
        session = SequenceSession([
            Response({'status': 'welcome'}),
            Response({'status': 'scope_check', 'prompt': {'id': 'scope', 'options': [{'value': '1'}]}}),
            Response({'status': 'options', 'prompt': {'id': 'choice', 'options': [{'value': 'FAQ_21'}]}}),
            Response({'status': 'answer', 'answer': {'faq_id': 'FAQ_21', 'html': '<p>Shown</p>'}}),
            Response({'status': 'rephrase', 'response': 'Which document?'}),
        ])
        case = {'id': 'x', 'surface': 'general_faq', 'message': 'Followup',
                'setup': {'prior_turns': [{'message': 'Earlier', 'expected_faq_id': 'FAQ_21'}]}}
        result = run_case(case, '1', 'http://example', lambda: session)
        self.assertEqual(result['setup_status'], 'established')
        self.assertEqual(session.calls[2][1], {'action': 'reply', 'retrieval_prompt_id': 'scope', 'value': '1'})

    def test_visible_option_and_handover_text_are_preserved(self):
        shown, handover = visible_details({'candidates': [{'candidate_key': 'FAQ_1', 'question': 'Which record?'}],
                                           'handover': {'reason': 1, 'html': '<p>Contact</p>'}},
                                          'application_help')
        self.assertEqual(shown, [{'id': 'FAQ_1', 'label': 'Which record?'}])
        self.assertEqual(handover, '<p>Contact</p>')

    def test_partial_progress_remains_valid_json(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / 'partial.json'
            output.write_text('{}')
            data = {'metadata': {'run_status': 'in_progress'}, 'observations': [{'case_id': 'x'}]}
            save_progress(output, data)
            self.assertEqual(json.loads(output.read_text()), data)

    def test_maps_related_and_options_without_claiming_clarification(self):
        self.assertEqual(classify({'status': 'faq_related', 'candidates': [{'candidate_key': 'FAQ_1'}]},
                                  'application_help'), ('related', ['FAQ_1']))
        self.assertEqual(classify({'status': 'options', 'prompt': {'options': [{'value': 'FAQ_2'},
                                                                                {'value': 'none'}]}},
                                  'general_faq'), ('options', ['FAQ_2']))
        self.assertEqual(classify({'status': 'faq_unavailable'}, 'application_help')[0], 'unavailable')
        self.assertEqual(classify({'status': 'faq_no_match'}, 'application_help')[0], 'not_covered')

    def test_independent_case_uses_new_session_and_records_missing_stages(self):
        session = Session(Response({'status': 'faq_confirm', 'candidates': [{'candidate_key': 'FAQ_21'}]}))
        case = {'id': 'x', 'surface': 'application_help', 'context': [], 'message': 'Synthetic question?'}
        t = iter([10, 12])
        result = run_case(case, '2014118', 'http://example', lambda: session, lambda: next(t))
        self.assertEqual(result['outcome'], 'confirm')
        self.assertEqual(result['shown_ids'], ['FAQ_21'])
        self.assertIsNone(result['ranked_ids'])
        self.assertEqual(result['latency_seconds'], 2)
        self.assertTrue(session.headers['X-Session-ID'].startswith('phase2-'))
        self.assertEqual(session.calls[0][1]['graph_id'], '2014118')

    def test_context_fixture_is_refused_before_network(self):
        case = {'id': 'x', 'surface': 'general_faq', 'context': [{'fixture': 'retrieval_timeout'}]}
        with self.assertRaises(ValueError):
            run_case(case, '1', 'http://example', lambda: self.fail('must not create a session'))

    def test_chat_prior_answer_is_selected_and_verified(self):
        session = SequenceSession([
            Response({'status': 'welcome'}),
            Response({'status': 'options', 'prompt': {'id': 'p', 'options': [{'value': 'FAQ_21'}]}}),
            Response({'status': 'answer', 'answer': {'faq_id': 'FAQ_21', 'html': '<p>Shown</p>'}}),
            Response({'status': 'rephrase', 'response': 'Which document?'}),
        ])
        case = {'id': 'x', 'surface': 'general_faq', 'context': [{'user': 'Earlier question'}],
                'message': 'What about that?',
                'setup': {'prior_turns': [{'message': 'Earlier question', 'expected_faq_id': 'FAQ_21'}]}}
        t = iter([10, 12])
        result = run_case(case, '1', 'http://example', lambda: session, lambda: next(t))
        self.assertEqual(result['outcome'], 'clarify')
        self.assertEqual(session.calls[2][1], {'action': 'reply', 'retrieval_prompt_id': 'p', 'value': 'FAQ_21'})
        self.assertEqual(result['setup_evidence']['turns'][0]['shown_answer']['html'], '<p>Shown</p>')

    def test_unexpected_prior_answer_is_inconclusive_and_target_not_sent(self):
        session = SequenceSession([Response({'status': 'welcome'}),
                                   Response({'status': 'options', 'prompt': {
                                       'id': 'p', 'options': [{'value': 'FAQ_22'}]}})])
        case = {'id': 'x', 'surface': 'general_faq', 'message': 'Followup',
                'setup': {'prior_turns': [{'message': 'Earlier', 'expected_faq_id': 'FAQ_21'}]}}
        result = run_case(case, '1', 'http://example', lambda: session)
        self.assertEqual((result['outcome'], result['setup_status']), ('unknown', 'inconclusive'))
        self.assertEqual(len(session.calls), 2)

    def test_panel_form_setup_reaches_field_and_preserves_it_after_prior_answer(self):
        field1 = {'id': 'Form0:Email', 'type': 'email'}
        field2 = {'id': 'Form0:A11', 'type': 'demo_file'}
        session = SequenceSession([
            Response({'status': 'question', 'field': field1, 'prompt_id': 'one'}),
            Response({'status': 'question', 'field': field2, 'prompt_id': 'two'}),
            Response({'status': 'faq_related', 'match_id': 'm',
                      'candidates': [{'candidate_key': 'FAQ_21'}]}),
            Response({'answered': True, 'faq_id': 'FAQ_21', 'faq_response': '<p>Shown</p>', 'field': field2}),
            Response({'status': 'faq_no_match'}),
        ])
        case = {'id': 'x', 'surface': 'application_help', 'message': 'What about that?',
                'setup': {'form_answers': [{'field_id': 'Form0:Email', 'value': 'fictional@example.test'}],
                          'target_field': 'Form0:A11',
                          'prior_turns': [{'message': 'Earlier', 'expected_faq_id': 'FAQ_21'}]}}
        t = iter([10, 11])
        result = run_case(case, '1', 'http://example', lambda: session, lambda: next(t))
        self.assertEqual(result['outcome'], 'not_covered')
        self.assertEqual(session.calls[-1][1], {'message': 'What about that?', 'scope': 'field'})
        self.assertEqual(result['setup_evidence']['form'][0]['field_id'], 'Form0:Email')

    def test_mismatched_or_submit_field_never_executes_answer(self):
        for field in ({'id': 'Form0:Other', 'type': 'text'}, {'id': 'Form0:A10', 'type': 'submit'}):
            with self.subTest(field=field):
                session = SequenceSession([Response({'status': 'question', 'field': field, 'prompt_id': 'one'})])
                case = {'id': 'x', 'surface': 'application_help', 'message': 'Help?',
                        'setup': {'form_answers': [{'field_id': 'Form0:A10', 'value': 'send'}],
                                  'target_field': 'Form0:A11'}}
                result = run_case(case, '1', 'http://example', lambda: session)
                self.assertEqual(result['setup_status'], 'inconclusive')
                self.assertEqual(len(session.calls), 1)

    def test_descriptive_context_needs_setup_and_unknown_keys_fail(self):
        with self.assertRaises(ValueError):
            validate_setup({'surface': 'general_faq', 'context': [{'user': 'earlier'}]})
        with self.assertRaises(ValueError):
            validate_setup({'surface': 'general_faq', 'setup': {'inject_timeout': True}})


if __name__ == '__main__':
    unittest.main()
