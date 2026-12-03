"""Transport safety checks only; these are not live behavioral evaluations."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from dcrai import registry
from faq_search import contract
from faq_search.api import create_app


def record(identifier):
    return dict(id=identifier, canonical_question=f'Question {identifier}',
                answer_text=f'Mapped answer {identifier}', citation='Fictional source',
                question_variants=['Synthetic question'])


class Retriever:
    def __init__(self):
        self._records_by_id = {f'FAQ_{i:02}': record(f'FAQ_{i:02}') for i in range(1, 56)}
        self._meta = {'model': 'existing-encoder', 'rows': []}
        self.calls = []

    def retrieve(self, query, top_k):
        self.calls.append((query, top_k))
        return [SimpleNamespace(id=identifier, score=0.95 - i / 100)
                for i, identifier in enumerate(self._records_by_id)][:top_k]


class WideContractTests(unittest.TestCase):
    def setUp(self):
        self.retriever = Retriever()
        self.client = create_app(retriever=self.retriever, api_key='fictional-key').test_client()
        self.headers = {'X-API-Key': 'fictional-key'}
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / 'records.json'
        self.path.write_text(json.dumps({'records': list(self.retriever._records_by_id.values())}))
        self.meta_path = Path(self.directory.name) / 'meta.json'
        self.meta_path.write_text(json.dumps(self.retriever._meta))

    def search(self, **parameters):
        return self.client.get('/api/faq/search/v3', query_string={'q': 'Fictional question', **parameters},
                               headers=self.headers)

    def test_wide_pool_is_not_reduced_by_score_or_margin(self):
        for count in contract.CANDIDATE_COUNTS:
            with self.subTest(count=count):
                response = self.search(candidate_count=count)
                self.assertEqual(response.status_code, 200)
                body = response.get_json()
                self.assertEqual(len(body['candidates']), count)
                self.assertEqual(set(body['candidates'][0]), {'id', 'score'})
                self.assertEqual(len(contract.hydrate_candidates(body, self.path, self.meta_path)), count)
                self.assertNotIn('answer_text', response.get_data(as_text=True))
                self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertEqual([count for _, count in self.retriever.calls], [3, 5, 10, 20, 55])

    def test_default_and_cache_counts_are_isolated(self):
        first = self.search().get_json()
        default_count = registry.get('FAQ_INTERNAL_CANDIDATES')
        self.assertEqual(first['candidate_count'], default_count)
        self.assertFalse(first['cached'])
        self.assertTrue(self.search(candidate_count=default_count).get_json()['cached'])
        self.assertFalse(self.search(candidate_count=5 if default_count == 3 else 3).get_json()['cached'])
        self.assertEqual(len(self.retriever.calls), 2)

    def test_post_and_auth_query_validation(self):
        response = self.client.post('/api/faq/search/v3', json={'q': 'Synthetic question', 'candidate_count': 5},
                                    headers=self.headers)
        self.assertEqual(len(response.get_json()['candidates']), 5)
        self.assertEqual(self.client.get('/api/faq/search/v3?q=x').status_code, 401)
        for value in (0, 4, 100, '10.5', '-3', 'junk'):
            with self.subTest(value=value):
                self.assertEqual(self.search(candidate_count=value).status_code, 400)
        for value in (True, 10.0, [], {}):
            with self.subTest(value=value):
                self.assertEqual(self.client.post('/api/faq/search/v3',
                    json={'q': 'Synthetic question', 'candidate_count': value}, headers=self.headers).status_code, 400)

    def test_mismatch_missing_duplicate_and_invalid_score_are_unavailable(self):
        body = self.search().get_json()
        mutations = [dict(body, catalogue_version='other'), dict(body, contract_version='other'), dict(body, index_version='other'),
                     dict(body, candidates=[{'id': 'missing', 'score': 0.8}]),
                     dict(body, candidates=body['candidates'][:1] * 2),
                     dict(body, candidates=[{'id': 'FAQ_01', 'score': float('nan')}]),
                     dict(body, candidates=[{'id': 'FAQ_01', 'score': True}]),
                     dict(body, candidate_count=True), dict(body, candidates='wrong')]
        for payload in mutations:
            with self.subTest(payload=payload):
                with self.assertRaises(contract.ContractError):
                    contract.hydrate_candidates(payload, self.path, self.meta_path)
        self.path.write_text(json.dumps({'records': [record('other')]}))
        with self.assertRaises(contract.ContractError):
            contract.hydrate_candidates(body, self.path, self.meta_path)

    def test_catalogue_hash_covers_answer_and_variants_but_not_record_order(self):
        version, records = contract.load_catalogue(self.path)
        self.assertEqual(version, contract.catalogue_version(dict(reversed(list(records.items())))))
        records['FAQ_01']['answer_text'] = 'Changed mapped answer'
        self.assertNotEqual(version, contract.catalogue_version(records))
        version = contract.catalogue_version(records)
        records['FAQ_01']['question_variants'].append('Changed variant')
        self.assertNotEqual(version, contract.catalogue_version(records))

    def test_reserved_transport_reuses_effect_route_but_embeds_only_question(self):
        text = 'Synthetic question ' + 'x' * 480
        encoded = contract.encode_query(text, 20)
        self.assertGreater(len(encoded), 500)
        self.assertEqual(contract.decode_query(encoded), (text, 20))
        response = self.client.get('/api/faq/search', query_string={'q': encoded}, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.get_json()['candidates']), 20)
        self.assertEqual(self.retriever.calls, [(text, 20)])
        self.assertIsNone(contract.decode_query('ordinary baseline question'))
        for invalid in ('[faq-candidates-v1:99] synthetic', '[faq-candidates-v1:10] ',
                        '[faq-candidates-v1:10] [faq-candidates-v1:3] nested'):
            with self.subTest(invalid=invalid):
                self.assertEqual(self.client.get('/api/faq/search', query_string={'q': invalid},
                                                headers=self.headers).status_code, 400)

    def test_measured_cosine_endpoint_drift_is_clamped_only_at_service_boundary(self):
        for score, expected in ((1.0000001192092896, 1.0), (-1.0000001192092896, -1.0),
                                (1.0017285346984863, 1.0)):
            with self.subTest(score=score):
                self.retriever.retrieve = lambda *args, **kwargs: [SimpleNamespace(id='FAQ_01', score=score)]
                # Distinct queries bypass the service cache.
                response = self.client.get('/api/faq/search/v3', query_string={'q': f'Synthetic {score}'},
                                           headers=self.headers)
                self.assertEqual(response.status_code, 200)
                payload = response.get_json()
                self.assertEqual(payload['candidates'][0]['score'], expected)
                self.assertEqual(contract.hydrate_candidates(payload, self.path, self.meta_path)[0]['score'], expected)
        for score in (1.0051, -1.0051, float('nan'), float('inf')):
            with self.subTest(invalid_score=score):
                with self.assertRaises(contract.ContractError):
                    contract.build_candidates([SimpleNamespace(id='FAQ_01', score=score)],
                                               self.retriever._records_by_id, self.retriever._meta)
        payload['candidates'][0]['score'] = 1.0000001192092896
        with self.assertRaises(contract.ContractError):
            contract.hydrate_candidates(payload, self.path, self.meta_path)

    def test_service_diagnostics_expose_only_allowlisted_code_and_numeric_score(self):
        for score, code in ((1.01, 'score_out_of_range'), (float('nan'), 'nonfinite_score')):
            with self.subTest(score=score):
                self.retriever.retrieve = lambda *args, **kwargs: [SimpleNamespace(id='FAQ_01', score=score)]
                with self.assertLogs('faq_search.api', level='ERROR') as logs:
                    self.assertEqual(self.search().status_code, 503)
                text = ' '.join(logs.output)
                self.assertIn('code=' + code, text)
                self.assertIn('score=', text)
                self.assertNotIn('Fictional question', text)
        # A future caller cannot accidentally put arbitrary strings in the
        # diagnostic code or numeric score, even if its exception message has data.
        def fail(*args, **kwargs):
            raise contract.ContractError('fictional private input', code='untrusted text', score='untrusted score')
        self.retriever.retrieve = fail
        with self.assertLogs('faq_search.api', level='ERROR') as logs:
            self.assertEqual(self.search().status_code, 503)
        text = ' '.join(logs.output)
        self.assertIn('code=contract_invalid score=None', text)
        self.assertNotIn('private input', text)
        self.assertNotIn('untrusted', text)

    def test_invalid_service_candidate_fails_with_503(self):
        self.retriever.retrieve = lambda *args, **kwargs: [SimpleNamespace(id='missing', score=0.9)]
        with self.assertLogs('faq_search.api', level='ERROR') as logs:
            self.assertEqual(self.search().status_code, 503)
        self.assertNotIn('Fictional question', str(logs.output))
        self.assertIn('code=unknown_candidate', str(logs.output))


if __name__ == '__main__':
    unittest.main()
