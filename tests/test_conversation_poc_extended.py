"""Offline checks of expanded fictional conversations and observable boundaries."""
import unittest
from pathlib import Path

from evals.support.conversation_poc_live import run_sequence
from evals.support.phase2_live import validate_setup
from evals.support.phase2_observations import load_cases
from tests.test_phase2_live import Response, SequenceSession


class ExtendedCasesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.cases = load_cases(Path('evals/cases/conversation_poc_extended_draft.json'))

    def test_parallel_surfaces_cover_same_review_scenarios(self):
        expected = {'short_reply_pending', 'explicit_correction', 'implicit_correction',
                    'danish_correction', 'topic_switch', 'return_to_topic', 'multiple_questions',
                    'unsupported', 'danish_followup', 'clarification_rejection', 'standalone_no_context'}
        for surface in ('general_faq', 'application_help'):
            cases = [case for case in self.cases.values() if case['surface'] == surface]
            self.assertEqual({case['category'] for case in cases}, expected)
            self.assertEqual(len(cases), len(expected))
            for case in cases:
                validate_setup(case)
                self.assertTrue(case['review_note'])
                self.assertTrue(all(set(step) == {'message'} for step in case['steps']))

    def test_pending_choice_then_correction_does_not_click_a_choice(self):
        case = self.cases['general_faq_explicit_correction']
        session = SequenceSession([
            Response({'status': 'welcome'}),
            Response({'status': 'answer', 'answer': {'faq_id': 'FAQ_P05', 'html': '<p>Shown</p>'}}),
            Response({'status': 'reference_clarify', 'prompt': {'id': 'old', 'options': [
                {'value': 'psychologist', 'label': 'psychologist'}, {'value': 'none', 'label': 'No'}]}}),
            Response({'status': 'options', 'searched_for': 'What about a doctor letter?'}),
        ])
        result = run_sequence(case, '2014118', 'http://local', lambda: session)
        self.assertEqual(result['setup_status'], 'established')
        self.assertEqual(result['sequence_status'], 'complete')
        self.assertEqual(session.calls[-1][1], {'message': 'No, I meant a letter from my doctor.'})
        self.assertNotIn('psychologist', result['steps'][-1]['observed']['searched_for'].lower())
        self.assertIn('doctor', result['steps'][-1]['observed']['searched_for'].lower())

    def test_switch_uses_separate_sessions_and_retains_visible_search(self):
        sessions = [SequenceSession([
            Response({'status': 'welcome'}),
            Response({'status': 'answer', 'answer': {'faq_id': 'FAQ_P05', 'html': '<p>Shown</p>'}}),
            Response({'status': 'options', 'searched_for': 'How much can I earn?'})]) for _ in range(2)]
        case = self.cases['general_faq_topic_switch']
        results = [run_sequence(case, '2014118', 'http://local', lambda: session) for session in sessions]
        self.assertNotEqual(sessions[0].headers['X-Session-ID'], sessions[1].headers['X-Session-ID'])
        for result in results:
            query = result['steps'][0]['observed']['searched_for'].lower()
            self.assertIn('earn', query)
            self.assertNotIn('statement', query)
            self.assertNotIn('documentation', query)
        # Sequence completion records I/O only; the reviewer must still evaluate semantic correctness.
        self.assertEqual([r['sequence_status'] for r in results], ['complete', 'complete'])

    def test_unoffered_prior_answer_prevents_correction(self):
        case = self.cases['application_help_danish_correction']
        session = SequenceSession([Response({'status': 'question'}),
                                   Response({'status': 'faq_none', 'response': 'No match'})])
        result = run_sequence(case, '2014118', 'http://local', lambda: session)
        self.assertEqual(result['setup_status'], 'inconclusive')
        self.assertEqual(result['sequence_status'], 'not_started')
        self.assertEqual(len(session.calls), 2)


if __name__ == '__main__':
    unittest.main()
