"""Offline validation for FAQ governance; these checks do not approve legal content."""
import copy
from pathlib import Path
import tempfile
import unittest

import numpy as np

from faq_search.governance import digest, fingerprint, validate


class FAQGovernanceTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        (self.root / 'source.md').write_text('synthetic source')
        (self.root / 'review.md').write_text('synthetic review')
        self.record = {'id': 'FAQ_1', 'canonical_question': 'Question?', 'question_variants': ['Variant?'],
                       'answer_text': 'A synthetic answer.', 'citation': 'Source', 'topic': 't',
                       'status': 'drafted_needs_review', 'availability': 'typed_only'}
        self.records = {'schema_version': 4, 'records': [self.record]}
        self.meta = {'source_schema_version': 4, 'num_rows': 2, 'dim': 2, 'model': 'synthetic',
                     'normalized': True, 'skip_unanswered': False, 'num_records_total': 1,
                     'num_records_covered': 1, 'rows': [
                         {'id': 'FAQ_1', 'row': 0, 'kind': 'canonical', 'variant_index': None,
                          'text': 'Question?', 'status': 'drafted_needs_review'},
                         {'id': 'FAQ_1', 'row': 1, 'kind': 'variant', 'variant_index': 0,
                          'text': 'Variant?', 'status': 'drafted_needs_review'}]}
        self.vectors = np.array([[1., 0.], [0., 1.]], dtype=np.float32)
        self.register = {'schema_version': 1, 'catalogue_schema_version': 4, 'entries': [
            {'id': 'FAQ_1', 'catalogue_fingerprint': fingerprint(self.record),
             'catalogue_status': self.record['status'], 'source_citation_as_recorded': 'Source',
             'owner': None, 'review': {'state': 'unreviewed', 'review_date': None, 'next_review_date': None}}]}
        self.coverage = {'schema_version': 1, 'needs': [{'id': 'need_1', 'need': 'A need',
            'candidate_faq_ids': ['FAQ_1'], 'coverage': 'uncertain', 'review_status': 'unreviewed',
            'research_locator': 'synthetic theme', 'source_candidate': 'source.md#section',
            'source_kind': 'guideline_snapshot', 'official_authority_and_currency_verified': False,
            'application_event_ids': [], 'candidate_variants_unpublished': ['Another question?']}]}

    def check(self):
        return validate(self.records, self.meta, self.vectors, self.register, self.coverage, root=self.root)

    def test_unreviewed_is_valid_but_not_automatically_approved(self):
        self.assertEqual(self.check(), [])
        self.assertEqual(self.register['entries'][0]['review']['state'], 'unreviewed')

    def test_catalogue_change_requires_updated_fingerprint(self):
        self.record['answer_text'] = 'Changed answer.'
        self.assertTrue(any('content changed' in e for e in self.check()))

    def test_approval_requires_provenance_and_review(self):
        e = self.register['entries'][0]
        e['review']['state'] = 'approved'
        self.assertGreaterEqual(len(self.check()), 3)
        e.update(owner='Responsible editor', source_version_or_effective_date='2025-06-25',
                 applicability_and_exclusions='As reviewed', source_locator_verified='source.md')
        e['review'].update(reviewer='Domain reviewer', review_date='2026-11-27', evidence='review.md')
        self.assertEqual(self.check(), [])

    def test_index_rows_and_vectors_are_bound_to_catalogue(self):
        self.meta['rows'][1]['text'] = 'Different variant'
        self.vectors[0] = [2, 0]
        errors = self.check()
        self.assertTrue(any('text or status mismatch' in e for e in errors))
        self.assertTrue(any('normalized' in e for e in errors))

    def test_missing_and_duplicate_ids_are_rejected(self):
        self.register['entries'].append(copy.deepcopy(self.register['entries'][0]))
        self.coverage['needs'][0]['candidate_faq_ids'] = ['FAQ_missing']
        errors = self.check()
        self.assertTrue(any('duplicate ID' in e for e in errors))
        self.assertTrue(any('candidate FAQ IDs' in e for e in errors))

    def test_invalid_source_locator_is_rejected(self):
        self.coverage['needs'][0]['source_candidate'] = '../missing'
        self.assertTrue(any('source locator' in e for e in self.check()))

    def test_internal_draft_cannot_be_claimed_as_verified_official_source(self):
        need = self.coverage['needs'][0]
        need.update(source_kind='internal_faq_draft', official_authority_and_currency_verified=True,
                    owner='Reviewer', source_version_or_effective_date='2026-11-27')
        self.assertTrue(any('verified sources' in e for e in self.check()))

    def test_snapshot_rejects_mixed_artifacts(self):
        paths = {key: self.root / (key + '.bin') for key in ('records', 'vectors', 'metadata')}
        for path in paths.values():
            path.write_bytes(b'synthetic')
        self.register['index_snapshot'] = {key: digest(path) for key, path in paths.items()}
        self.assertEqual(validate(self.records, self.meta, self.vectors, self.register,
                                  self.coverage, root=self.root, paths=paths), [])
        paths['vectors'].write_bytes(b'different')
        self.assertTrue(any('vectors: index snapshot hash mismatch' in e for e in
                            validate(self.records, self.meta, self.vectors, self.register,
                                     self.coverage, root=self.root, paths=paths)))


if __name__ == '__main__':
    unittest.main()
