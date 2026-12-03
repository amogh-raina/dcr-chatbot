"""Only synthetic mocked HTTP responses; no Portal or model calls."""
import unittest

from evals.runners.staged_live import run_case
from tests.test_phase2_live import Response, SequenceSession


class StagedLiveTests(unittest.TestCase):
    def test_scope_and_expected_choice_must_be_offered(self):
        case = {'id': 'x', 'surface': 'faq', 'turns': [
            {'message': 'First?', 'expect': {'answer': ['FAQ_21']}},
            {'message': 'Why?', 'followup': True, 'expect': {'no_answer': True}}]}
        session = SequenceSession([Response({'status': 'welcome'}),
            Response({'status': 'scope_check', 'prompt': {'id': 'a', 'options': [{'value': '1'}]}}),
            Response({'status': 'confirm', 'prompt': {'id': 'b', 'options': [{'value': 'FAQ_21'}]}}),
            Response({'status': 'answer', 'answer': {'faq_id': 'FAQ_21', 'html': '<p>answer</p>'}}),
            Response({'status': 'no_match', 'searched_for': 'why'})])
        result = run_case(case, '1', 'http://local', lambda: session)
        self.assertEqual(result['sequence_status'], 'complete')
        self.assertEqual([event['action'] for event in result['turns'][0]['events']],
                         ['message', 'confirm_scope', 'select_provisional_expected'])
        self.assertEqual(result['turns'][1]['events'][0]['response']['searched_for'], 'why')

    def test_missing_answer_stops_contextual_followup(self):
        case = {'id': 'x', 'surface': 'faq', 'turns': [
            {'message': 'First?', 'expect': {'answer': ['FAQ_21']}},
            {'message': 'Why?', 'followup': True}]}
        session = SequenceSession([Response({'status': 'welcome'}),
                                   Response({'status': 'no_match'})])
        result = run_case(case, '1', 'http://local', lambda: session)
        self.assertEqual(result['sequence_status'], 'inconclusive')
        self.assertEqual(len(session.calls), 2)

    def test_missing_field_stops_before_question(self):
        case = {'id': 'x', 'surface': 'help', 'field': 'Form0:Email',
                'turns': [{'message': 'First?', 'expect': {'no_answer': True}}]}
        session = SequenceSession([Response({'status': 'question', 'field': {'id': 'Form0:Other'}})])
        result = run_case(case, '1', 'http://local', lambda: session)
        self.assertEqual(result['setup_status'], 'inconclusive')
        self.assertEqual(len(session.calls), 1)

    def test_never_selects_unexpected_or_unoffered_option(self):
        case = {'id': 'x', 'surface': 'faq', 'turns': [
            {'message': 'First?', 'expect': {'answer': ['FAQ_21']}}]}
        session = SequenceSession([Response({'status': 'welcome'}),
            Response({'status': 'confirm', 'prompt': {'id': 'b', 'options': [{'value': 'FAQ_22'}]}})])
        result = run_case(case, '1', 'http://local', lambda: session)
        self.assertFalse(result['turns'][0]['expected_answer_established'])
        self.assertEqual(len(session.calls), 2)

    def test_clarification_selection_is_grounded_in_current_exact_label(self):
        case = {'id': 'x', 'surface': 'faq', 'turns': [
            {'message': 'What about it?', 'select_labels': ['Medical records'],
             'expect': {'answer': ['FAQ_21']}}]}
        session = SequenceSession([Response({'status': 'welcome'}),
            Response({'status': 'reference_clarify', 'prompt': {'id': 'p', 'options': [
                {'value': '0', 'label': 'Medical records'}, {'value': '1', 'label': 'Personal statement'}]}}),
            Response({'status': 'answer', 'answer': {'faq_id': 'FAQ_21', 'html': '<p>answer</p>'}})])
        result = run_case(case, '1', 'http://local', lambda: session)
        self.assertEqual(result['sequence_status'], 'complete')
        self.assertEqual(session.calls[-1][1]['value'], '0')
        self.assertTrue(result['turns'][0]['expected_answer_established'])

    def test_ambiguous_or_unoffered_clarification_label_is_inconclusive(self):
        case = {'id': 'x', 'surface': 'faq', 'turns': [
            {'message': 'What about it?', 'select_labels': ['Medical records']}]}
        session = SequenceSession([Response({'status': 'welcome'}),
            Response({'status': 'reference_clarify', 'prompt': {'id': 'p', 'options': [
                {'value': '0', 'label': 'Personal statement'}]}})])
        result = run_case(case, '1', 'http://local', lambda: session)
        self.assertEqual(result['sequence_status'], 'inconclusive')
        self.assertEqual(len(session.calls), 2)

    def test_reviewed_pending_prerequisite_missing_stops_and_records_operational_failure(self):
        case = {'id': 'x', 'surface': 'faq', 'turns': [
            {'message': 'Initial?'}, {'message': 'Replacement?'}],
            'reviewed_semantics': {'target_turns': [2], 'prerequisites': [
                {'after_turn': 1, 'kind': 'actual_pending_clarification'}]}}
        session = SequenceSession([Response({'status': 'welcome'}), Response({'status': 'unavailable'})])
        result = run_case(case, '1', 'http://local', lambda: session)
        self.assertEqual(result['sequence_status'], 'inconclusive')
        self.assertEqual(result['prerequisite_assessments'][0]['status'], 'missing')
        self.assertEqual(result['operational_failures'][0]['status'], 'unavailable')
        self.assertEqual(len(session.calls), 2)

    def test_pending_clarification_requires_semantic_review_even_when_visible(self):
        case = {'id': 'x', 'surface': 'help', 'turns': [
            {'message': 'Initial?'}, {'message': 'Subject', 'requires_pending_clarification': True}]}
        session = SequenceSession([Response({'status': 'welcome'}),
            Response({'status': 'faq_reference_clarify', 'response': 'Which aspect?'}),
            Response({'status': 'faq_no_match'})])
        result = run_case(case, '1', 'http://local', lambda: session)
        self.assertEqual(result['sequence_status'], 'inconclusive')
        self.assertEqual(result['prerequisite_assessments'][0]['status'], 'review_required')
        self.assertEqual(len(result['turns']), 2)

    def test_earlier_answer_prerequisite_is_checked_at_target_turn(self):
        case = {'id': 'x', 'surface': 'faq', 'turns': [
            {'message': 'First?', 'expect': {'answer': ['FAQ_21']}},
            {'message': 'Second?'}, {'message': 'Return?'}],
            'reviewed_semantics': {'target_turns': [3], 'prerequisites': [
                {'after_turn': 1, 'kind': 'displayed_answer'}]}}
        session = SequenceSession([Response({'status': 'welcome'}), Response({'status': 'no_match'}),
                                   Response({'status': 'no_match'})])
        result = run_case(case, '1', 'http://local', lambda: session)
        self.assertEqual(result['sequence_status'], 'inconclusive')
        self.assertEqual(len(session.calls), 3)
        self.assertEqual(result['prerequisite_assessments'][0]['after_turn'], 1)

    def test_malformed_prerequisite_is_rejected_before_network(self):
        case = {'id': 'x', 'surface': 'faq', 'turns': [{'message': 'First?'}, {'message': 'Next?'}],
                'reviewed_semantics': {'target_turns': [2], 'prerequisites': [
                    {'after_turn': 2, 'kind': 'displayed_answer'}]}}
        session = SequenceSession([])
        result = run_case(case, '1', 'http://local', lambda: session)
        self.assertEqual(result['setup_status'], 'inconclusive')
        self.assertEqual(session.calls, [])

    def test_help_setup_answers_are_verified_before_field_help(self):
        case = {'id': 'x', 'surface': 'help', 'field': 'Form0:A5',
                'setup': {'form_answers': [{'field_id': 'Form0:Email', 'value': 'fiction@example.invalid'}]},
                'turns': [{'message': 'What does a personal statement add?'}]}
        session = SequenceSession([
            Response({'status': 'question', 'field': {'id': 'Form0:Email', 'type': 'email'}, 'prompt_id': 'email'}),
            Response({'status': 'question', 'field': {'id': 'Form0:A5', 'type': 'file'}, 'prompt_id': 'file'}),
            Response({'status': 'faq_no_match', 'field': {'id': 'Form0:A5'}})])
        result = run_case(case, '1', 'http://local', lambda: session)
        self.assertEqual(result['sequence_status'], 'complete')
        self.assertEqual(session.calls[1][1]['value'], 'fiction@example.invalid')
        self.assertEqual(session.calls[2][1]['scope'], 'field')
        self.assertTrue(result['turns'][0]['field_unchanged'])

    def test_opt_in_diagnostics_record_only_safe_metadata_and_state_hash(self):
        class DiagnosticSession(SequenceSession):
            def get(self, url, timeout):
                return Response({'settings': {'DEMO_VERSION': '1.0.0', 'secret': 'never recorded'},
                                 'field_id': 'Form0:A5', 'application_marking_version': 'abc',
                                 'registry_version': 'v3', 'unknown_payload': 'never recorded',
                                 'last_search': {'retrieved': ['FAQ_1'], 'contract_version': 'v1', 'message': 'never recorded'},
                                 'interpretation': {'intent': 'follow_up', 'context_references': ['turn_1'],
                                                    'resolved_question': 'never recorded'}})
        session = DiagnosticSession([
            Response({'status': 'question', 'field': {'id': 'Form0:A5'}}),
            Response({'status': 'faq_no_match', 'field': {'id': 'Form0:A5'}})])
        case = {'id': 'x', 'surface': 'help', 'field': 'Form0:A5',
                'turns': [{'message': 'What is needed?'}]}
        result = run_case(case, '1', 'http://local', lambda: session, diagnostics=True)
        self.assertEqual(result['runtime_metadata']['registry_version'], 'v3')
        self.assertTrue(result['turns'][0]['application_marking_unchanged'])
        self.assertNotIn('unknown_payload', result['runtime_metadata'])
        self.assertEqual(result['runtime_metadata']['settings'], {'DEMO_VERSION': '1.0.0'})
        self.assertEqual(result['runtime_metadata']['last_search'],
                         {'retrieved': ['FAQ_1'], 'contract_version': 'v1'})
        self.assertEqual(result['runtime_metadata']['interpretation'],
                         {'intent': 'follow_up', 'context_references': ['turn_1']})


if __name__ == '__main__':
    unittest.main()
