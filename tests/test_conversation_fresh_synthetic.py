"""Offline checks for wholly fictional, ungraded multi-turn evaluation inputs."""
import unittest
from pathlib import Path

from evals.support.conversation_poc_live import run_sequence
from evals.support.phase2_live import validate_setup
from evals.support.phase2_observations import load_cases
from tests.test_phase2_live import Response, SequenceSession


class FreshSyntheticCasesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.cases = load_cases(Path('evals/cases/conversation_fresh_synthetic_draft.json'))

    def test_each_surface_covers_same_independent_scenarios(self):
        expected = {'standalone', 'ambiguous_reference', 'correct_subject', 'return_to_topic',
                    'two_questions', 'unsupported', 'danish_correction'}
        for surface in ('general_faq', 'application_help'):
            rows = [c for c in self.cases.values() if c['surface'] == surface]
            self.assertEqual(len(rows), len(expected))
            self.assertEqual({c['category'] for c in rows}, expected)
            for row in rows:
                validate_setup(row)
                self.assertTrue(row['review_note'])
                self.assertTrue(all(set(step) == {'message'} for step in row['steps']))

    def test_faq_correction_is_sent_as_text_after_clarification(self):
        case = self.cases['general_faq_fresh_correct_subject']
        session = SequenceSession([
            Response({'status': 'welcome'}),
            Response({'status': 'answer', 'answer': {'faq_id': 'FAQ_P05', 'html': '<p>Prior answer.</p>'}}),
            Response({'status': 'reference_clarify', 'prompt': {'id': 'p', 'options': [
                {'value': '0', 'label': 'psychologist'}, {'value': 'none', 'label': 'No'}]}}),
            Response({'status': 'confirm', 'searched_for': 'Does a doctor letter help?'})])
        result = run_sequence(case, '1', 'http://local', lambda: session)
        self.assertEqual(result['sequence_status'], 'complete')
        self.assertEqual(session.calls[-1][1], {'message': 'Actually, I meant a letter from a doctor.'})
        self.assertNotIn('psychologist', result['steps'][-1]['observed']['searched_for'].lower())

    def test_unavailable_response_is_captured_without_assuming_no_answer(self):
        case = self.cases['application_help_fresh_standalone']
        session = SequenceSession([Response({'status': 'question'}),
                                   Response({'status': 'faq_unavailable', 'response': 'Service unavailable.'})])
        result = run_sequence(case, '1', 'http://local', lambda: session)
        self.assertEqual(result['steps'][0]['observed']['status'], 'faq_unavailable')
        self.assertNotEqual(result['steps'][0]['observed']['status'], 'faq_no_match')
        # Completion records that requests ran; it is not a correctness grade.
        self.assertEqual(result['sequence_status'], 'complete')

    def test_required_prior_answer_is_not_injected_when_setup_fails(self):
        case = self.cases['application_help_fresh_ambiguous_reference']
        session = SequenceSession([Response({'status': 'question'}),
                                   Response({'status': 'faq_none', 'response': 'No match.'})])
        result = run_sequence(case, '1', 'http://local', lambda: session)
        self.assertEqual(result['setup_status'], 'inconclusive')
        self.assertEqual(result['sequence_status'], 'not_started')
        self.assertEqual(len(session.calls), 2)


if __name__ == '__main__':
    unittest.main()
