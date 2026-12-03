import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from faq_search import knowledge_release as release
from faq_search.embeddings import CONFIG, HostedEncoder


class Encoder:
    def __init__(self):
        self.calls = []

    def encode(self, texts):
        self.calls.extend(texts)
        array = np.zeros((len(texts), CONFIG['dimensions']), dtype=np.float32)
        array[:, 0] = 1
        return array


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.records = {'schema_version': 1, 'records': [
            {'id': 'A', 'canonical_question': 'First?', 'question_variants': ['Variant?'], 'answer_text': 'One'},
            {'id': 'B', 'canonical_question': 'Second?', 'question_variants': [], 'answer_text': 'Two'}]}
        self.source = self.root / 'source.json'
        self.save()

    def save(self):
        self.source.write_text(json.dumps(self.records), encoding='utf-8')

    def test_incremental_reuse_and_tampering(self):
        enc = Encoder()
        first = self.root / 'first'
        self.assertEqual(release.build(self.source, first, encoder=enc), 3)
        self.records['records'][0]['answer_text'] = 'Changed'
        self.records['records'].reverse()
        self.save()
        second = self.root / 'second'
        self.assertEqual(release.build(self.source, second, previous=first, encoder=enc), 0)
        self.assertEqual(len(enc.calls), 3)
        release.validate(second)
        (second / 'questions_answers.txt').write_text('tampered')
        with self.assertRaises(ValueError):
            release.validate(second)

    def test_changed_and_deleted_questions(self):
        first = self.root / 'first'
        release.build(self.source, first, encoder=Encoder())
        self.records['records'].pop()
        self.records['records'][0]['question_variants'] = ['New?']
        self.save()
        enc = Encoder()
        self.assertEqual(release.build(self.source, self.root / 'second', previous=first, encoder=enc), 1)
        self.assertEqual(enc.calls, ['New?'])

    def test_changed_model_reembeds_every_text(self):
        first = self.root / 'first'
        release.build(self.source, first, encoder=Encoder())
        meta_path = first / 'faq_embeddings_meta.json'
        meta = json.loads(meta_path.read_text())
        meta['embedding_config']['model'] = 'previous-model'
        meta['model'] = 'previous-model'
        meta['config_fingerprint'] = release.fingerprint(meta['embedding_config'])
        release.write_json(meta_path, meta)
        manifest_path = first / 'manifest.json'
        manifest = json.loads(manifest_path.read_text())
        manifest['files'][meta_path.name] = release.digest(meta_path)
        release.write_json(manifest_path, manifest)
        enc = Encoder()
        self.assertEqual(release.build(self.source, self.root / 'next', previous=first, encoder=enc), 3)
        self.assertEqual(len(enc.calls), 3)

    def test_hosted_request_is_pinned_and_errors_are_sanitized(self):
        response = unittest.mock.Mock()
        response.json.return_value = {'model': CONFIG['model'], 'data': [{'index': 0, 'embedding': [1.0] * CONFIG['dimensions']}]}
        with patch('faq_search.embeddings.reliability.request', return_value=response) as post:
            result = HostedEncoder('secret').encode([' test '])
        self.assertAlmostEqual(float(np.linalg.norm(result)), 1.0, places=5)
        self.assertEqual(post.call_args.kwargs['timeout'], 8)
        self.assertEqual(post.call_args.kwargs['json']['provider'], {'only': ['deepinfra/us'], 'allow_fallbacks': False})
        self.assertEqual(post.call_args.kwargs['json']['input'], ['test'])
        response.json.return_value['model'] = CONFIG['response_model']
        with patch('faq_search.embeddings.reliability.request', return_value=response):
            self.assertEqual(HostedEncoder('secret').encode(['test']).shape, (1, CONFIG['dimensions']))
        response.json.return_value['model'] = 'unrequested-model'
        with patch('faq_search.embeddings.reliability.request', return_value=response):
            with self.assertRaisesRegex(RuntimeError, 'Embedding provider unavailable'):
                HostedEncoder('secret').encode(['test'])
        response.json.return_value = {'data': [{'index': 0, 'embedding': [float('nan')]}]}
        with patch('faq_search.embeddings.reliability.request', return_value=response):
            with self.assertRaisesRegex(RuntimeError, 'Embedding provider unavailable'):
                HostedEncoder('secret').encode(['test'])


if __name__ == '__main__':
    unittest.main()
