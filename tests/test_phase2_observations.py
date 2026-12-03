"""Offline checks for provisional Phase 2 observation reporting."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evals.support.phase2_observations import load_cases, report, validate
from evals.support import phase2_provenance


class Phase2ObservationsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'cases.json'
        self.path.write_text(json.dumps({'review_status': 'draft_needs_human_review', 'cases': [
            {'id': 'x', 'surface': 'general_faq', 'acceptable_outcomes_draft': ['clarify']},
            {'id': 'y', 'surface': 'application_help', 'acceptable_outcomes_draft': ['unavailable']},
        ]}))
        self.cases = load_cases(self.path)[1]
        self.data = {'metadata': {}, 'observations': [
            {'case_id': 'x', 'repeat': 1, 'surface': 'general_faq', 'outcome': 'related',
             'ranked_ids': ['FAQ_1'], 'exposed_ids': [], 'shown_ids': None, 'latency_seconds': 1.5},
            {'case_id': 'y', 'repeat': 1, 'surface': 'application_help', 'outcome': 'unavailable',
             'latency_seconds': 2.5},
        ]}

    def test_preserves_unavailable_related_and_missing_stages_without_grading(self):
        text = report(self.path, self.data)
        self.assertIn('| related | 1 |', text)
        self.assertIn('| unavailable | 1 |', text)
        self.assertIn('| Exposed candidates | 1 / 2 |', text)
        self.assertIn('| Displayed FAQ IDs | 0 / 2 |', text)
        self.assertIn('median: 2.00 s', text)
        self.assertIn('not correctness or legal assessments', text)
        self.assertNotIn('correctness rate', text)

    def test_rejects_unknown_case_or_surface(self):
        self.data['observations'][0]['case_id'] = 'z'
        with self.assertRaises(ValueError):
            validate(self.data, self.cases)
        self.data['observations'][0]['case_id'] = 'x'
        self.data['observations'][0]['surface'] = 'application_help'
        with self.assertRaises(ValueError):
            validate(self.data, self.cases)

    def test_rejects_duplicate_and_malformed_observations(self):
        self.data['observations'].append(dict(self.data['observations'][0]))
        with self.assertRaises(ValueError):
            validate(self.data, self.cases)
        self.data['observations'].pop()
        self.data['observations'][0]['latency_seconds'] = float('nan')
        with self.assertRaises(ValueError):
            validate(self.data, self.cases)
        self.data['observations'][0]['latency_seconds'] = None
        self.data['observations'][0]['outcome'] = 'not_a_category'
        with self.assertRaises(ValueError):
            validate(self.data, self.cases)

    def test_duplicate_case_ids_are_rejected(self):
        self.path.write_text(json.dumps({'cases': [{'id': 'x'}, {'id': 'x'}]}))
        with self.assertRaises(ValueError):
            load_cases(self.path)

    def test_reports_unknown_and_missing_provenance_separately(self):
        self.data['metadata'].update(graph_revision='2014118@unknown', mode='unknown',
                                     provider='running app; not independently verified', date='2026-11-27')
        text = report(self.path, self.data)
        self.assertIn('Explicitly unknown or unverified provenance: graph_revision, mode, provider.', text)
        self.assertIn('Missing provenance: code_revision', text)
        self.assertIn('| x | 1 | general_faq | related | unavailable |', text)

    def test_answerability_is_observed_not_a_correctness_score(self):
        self.data['observations'][0]['answerability'] = {'FAQ_1': 'related'}
        self.data['observations'][0]['shown_ids'] = []
        text = report(self.path, self.data)
        self.assertIn('| Answerability tiers | 1 / 2 |', text)
        self.assertIn('| x | 1 | general_faq | related | (none) |', text)
        self.data['observations'][0]['answerability'] = {'FAQ_1': 'approved'}
        with self.assertRaises(ValueError):
            validate(self.data, self.cases)

    def test_local_provenance_never_claims_running_application_values(self):
        root = Path(self.tmp.name)
        source = root / 'faq_search/data/faq_qa_records.json'
        source.parent.mkdir(parents=True)
        source.write_bytes(b'fictional corpus')
        snap = {'version': 'local-registry', 'prompts_version': 'local-prompt',
                'settings': {'DECISIONS_MODEL': 'test-model', 'OUTCOME_MODE': 'dcr'}}
        with patch.object(phase2_provenance, '_git', side_effect=[b'abc123\n', b'diff bytes', b'untracked\0']), \
             patch.object(phase2_provenance.registry, 'snapshot', return_value=snap), \
             patch.object(phase2_provenance.registry, 'SETTINGS', {}):
            got = phase2_provenance.collect_local(root)
        self.assertEqual(got['code_revision'], 'abc123')
        self.assertTrue(got['untracked_present'])
        self.assertIsNotNone(got['local_files_sha256']['faq_records'])
        self.assertIsNone(got['local_files_sha256']['faq_vectors'])
        self.assertIn('running app values are not verified', got['scope'])
        self.assertNotIn('graph_revision', got)

    def test_local_provenance_marks_unavailable_git_data(self):
        with patch.object(phase2_provenance, '_git', return_value=None), \
             patch.object(phase2_provenance.registry, 'snapshot', side_effect=OSError('missing')):
            got = phase2_provenance.collect_local(self.tmp.name)
        self.assertIsNone(got['code_revision'])
        self.assertIsNone(got['tracked_diff_sha256'])
        self.assertIsNone(got['untracked_present'])
        self.assertIsNone(got['observer_config'])


if __name__ == '__main__':
    unittest.main()
