"""Synthetic sequence driver tests; no service or model calls."""
import unittest
from unittest.mock import Mock, patch

import requests

from evals.support.conversation_poc_live import BoundedSession, run_sequence
from tests.test_phase2_live import Response, SequenceSession


class DriverTests(unittest.TestCase):
    def test_private_eval_login_is_not_sent_to_unencrypted_remote_hosts(self):
        session = Mock(headers={})
        with patch.dict('os.environ', {'DCR_EVAL_USERNAME': 'fictional', 'DCR_EVAL_PASSWORD': 'private-fixture'}):
            bounded = BoundedSession(session, 4)
        self.assertEqual(session.auth, ('fictional', 'private-fixture'))
        with self.assertRaisesRegex(ValueError, 'HTTPS'):
            bounded.post('http://example.invalid/chat', json={}, timeout=4)
        session.post.assert_not_called()
        bounded.post('http://127.0.0.1:8080/chat', json={}, timeout=4)
        session.post.assert_called_once()

    def test_partial_eval_login_fails_before_network_work(self):
        with patch.dict('os.environ', {'DCR_EVAL_USERNAME': 'fictional', 'DCR_EVAL_PASSWORD': ''}):
            with self.assertRaisesRegex(ValueError, 'both'):
                BoundedSession(Mock(headers={}), 4)

    def test_each_distinct_action_has_a_unique_request_id_and_bounded_timeout(self):
        session = Mock(headers={'X-Session-ID': 'fictional-session'})
        bounded = BoundedSession(session, 4)
        bounded.post('http://local/chat', json={'message': 'First'}, timeout=10)
        bounded.post('http://local/chat', json={'message': 'Second'}, timeout=10)
        calls = session.post.call_args_list
        identifiers = [call.kwargs['headers']['X-Conversation-Request-ID'] for call in calls]
        self.assertNotEqual(*identifiers)
        self.assertTrue(all(len(value) == 32 for value in identifiers))
        self.assertTrue(all(call.kwargs['timeout'] == 4 for call in calls))
        self.assertEqual(session.headers['X-Session-ID'], 'fictional-session')

    def test_retains_partial_steps_on_network_error_and_records_latency(self):
        session = SequenceSession([Response({'status': 'welcome'}), Response({'status': 'rephrase'})])
        original = session.post
        def post(url, json, timeout, headers=None):
            if len(session.calls) >= 2:
                raise requests.ReadTimeout()
            return original(url, json, timeout, headers=headers)
        case = {'id': 'x', 'surface': 'general_faq', 'message': 'First', 'steps': [
            {'message': 'First'}, {'message': 'Second'}]}
        with patch.object(session, 'post', side_effect=post):
            result = run_sequence(case, '1', 'http://local', lambda: session)
        self.assertEqual(result['sequence_status'], 'error')
        self.assertEqual(result['error'], 'ReadTimeout')
        self.assertEqual(len(result['steps']), 1)
        self.assertIn('latency_seconds', result['steps'][0])

    def test_chat_choice_is_only_selected_when_shown(self):
        session = SequenceSession([Response({'status': 'welcome'}),
            Response({'status': 'reference_clarify', 'prompt': {'id': 'secret', 'options': [
                {'value': 'medical_records', 'label': 'Medical records'}]}}),
            Response({'status': 'answer', 'searched_for': 'medical records recency'})])
        case = {'id': 'x', 'surface': 'general_faq', 'message': 'How recent?', 'steps': [
            {'message': 'How recent?'}, {'select_label': 'medical'}]}
        result = run_sequence(case, '1', 'http://local', lambda: session, timeout=4)
        self.assertEqual(result['sequence_status'], 'complete')
        self.assertEqual(session.calls[-1][1]['retrieval_prompt_id'], 'secret')
        self.assertNotIn('id', result['steps'][0]['observed']['prompt'])
        self.assertEqual(result['steps'][-1]['observed']['searched_for'], 'medical records recency')

    def test_help_choice_and_snapshots(self):
        session = SequenceSession([Response({'status': 'question'}),
            Response({'status': 'faq_reference_clarify', 'match_id': 'm', 'candidates': [
                {'candidate_key': 'medical_records', 'question': 'Medical records'}]}),
            Response({'status': 'faq_none', 'searched_for': 'medical records'})])
        case = {'id': 'x', 'surface': 'application_help', 'message': 'It?', 'steps': [
            {'message': 'It?'}, {'select': 'medical_records'}]}
        result = run_sequence(case, '1', 'http://local', lambda: session, snapshot=lambda session, base: {'fictional': 1})
        self.assertEqual(session.calls[-1][0], 'http://local/application/confirm')
        self.assertEqual(result['form_before'], result['form_after'])
        self.assertEqual(result['sequence_status'], 'complete')

    def test_unmet_setup_and_unoffered_choice_stop(self):
        case = {'id': 'x', 'surface': 'general_faq', 'message': 'Next', 'setup': {
            'prior_turns': [{'message': 'Earlier', 'expected_faq_id': 'FAQ_21'}]}}
        session = SequenceSession([Response({'status': 'welcome'}), Response({'status': 'none'})])
        result = run_sequence(case, '1', 'http://local', lambda: session)
        self.assertEqual(result['setup_status'], 'inconclusive')
        self.assertEqual(len(session.calls), 2)
        case = {'id': 'x', 'surface': 'general_faq', 'message': 'Next', 'steps': [
            {'message': 'Next'}, {'select': 'not_offered'}]}
        session = SequenceSession([Response({'status': 'welcome'}), Response({'status': 'none'})])
        result = run_sequence(case, '1', 'http://local', lambda: session)
        self.assertEqual(result['sequence_status'], 'inconclusive')
        self.assertEqual(len(session.calls), 2)

    def test_typed_clarification_requires_observed_status(self):
        case = {'id': 'x', 'surface': 'application_help', 'message': 'It?', 'steps': [
            {'message': 'It?'}, {'require_status': 'faq_none'}, {'message': 'Medical records'}]}
        session = SequenceSession([Response({'status': 'question'}), Response({'status': 'faq_none'}),
                                   Response({'status': 'answer', 'searched_for': 'medical records'})])
        result = run_sequence(case, '1', 'http://local', lambda: session)
        self.assertEqual(result['sequence_status'], 'complete')
        self.assertEqual(result['steps'][-1]['observed']['searched_for'], 'medical records')


if __name__ == '__main__':
    unittest.main()
