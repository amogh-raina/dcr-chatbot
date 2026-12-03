"""Offline checks on the reusable synthetic paired evaluation inputs."""
import unittest
from pathlib import Path

from evals.support.phase2_live import validate_setup
from evals.support.phase2_observations import load_cases


class ConversationPocCasesTest(unittest.TestCase):
    def test_cases_cover_both_surfaces_and_validate_setup(self):
        _, cases = load_cases(Path('evals/cases/conversation_poc_paired_draft.json'))
        categories = {'chain', 'correction', 'ambiguity', 'switch', 'unsupported', 'multiple', 'danish'}
        for surface in ('general_faq', 'application_help'):
            actual = {c['category'] for c in cases.values() if c['surface'] == surface}
            self.assertTrue(categories <= actual)
        for case in cases.values():
            setup = validate_setup(case)
            if case['category'] == 'chain':
                self.assertEqual(len(setup['prior_turns']), 2)
            if case['category'] == 'form_isolation':
                self.assertEqual(setup['target_field'], 'Form0:A11')
                self.assertTrue(setup['form_answers'])


if __name__ == '__main__':
    unittest.main()
