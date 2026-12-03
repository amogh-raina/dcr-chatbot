import json
import unittest
from unittest.mock import Mock, patch

from dcrai.llm import provider, retrieval_llm


class OpenRouterTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict('os.environ', {'LLM_PROVIDER': 'openrouter', 'OPENROUTER_API_KEY': 'test-key',
                                             'OPENROUTER_MODEL': 'example/model',
                                             'OPENROUTER_PROVIDER': 'example/fp4'}, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        provider._models_cache.update(at=0, models=None)
        self.metadata = Mock(return_value=Mock(status_code=200, json=lambda: {'data': [
            {'id': 'example/model', 'reasoning': {'mandatory': False}}]}))
        self.post = Mock()
        transport = patch.object(provider, '_request', side_effect=lambda method, url, **kwargs:
                          self.metadata(url, **kwargs) if method == 'GET' else self.post(url, **kwargs))
        transport.start()
        self.addCleanup(transport.stop)
        self.addCleanup(lambda: provider._models_cache.update(at=0, models=None))

    def test_structured_route_and_validation(self):
        post = self.post
        post.return_value = Mock(status_code=200, json=lambda: {
            'model': 'actual/model', 'provider': 'Example',
            'choices': [{'finish_reason': 'stop', 'message': {'content': '{"ok":true}'}}],
            'usage': {'prompt_tokens': 3, 'completion_tokens': 2, 'total_tokens': 5}})
        schema = {'type': 'object', 'required': ['ok'], 'additionalProperties': False,
                  'properties': {'ok': {'type': 'boolean'}}}
        response = provider.client(1).responses.create(model='ignored', instructions='instructions', input='{}',
                    text={'format': {'name': 'conversation_turn_v3', 'schema': schema}}, timeout=1)
        body = post.call_args.kwargs['json']
        self.assertEqual(body['provider'], {'only': ['example/fp4'], 'allow_fallbacks': False,
                                            'require_parameters': True})
        self.assertEqual(body['reasoning'], {'enabled': False, 'exclude': True})
        self.assertEqual(json.loads(response.output_text), {'ok': True})
        self.assertEqual(response.provider, 'Example')
        post.return_value.json = lambda: {'choices': [{'finish_reason': 'stop',
                                                       'message': {'content': '{"ok":"yes"}'}}]}
        with self.assertRaises(provider.ProviderError):
            provider.client(1).responses.create(model='ignored', instructions='', input='',
                        text={'format': {'name': 'x', 'schema': schema}}, timeout=1)

    def test_reported_reasoning_fails_closed(self):
        post = self.post
        post.return_value = Mock(status_code=200, json=lambda: {
            'choices': [{'finish_reason': 'stop', 'message': {'content': '{"ok":true}'}}],
            'usage': {'completion_tokens_details': {'reasoning_tokens': 2}}})
        with self.assertRaises(provider.ProviderError):
            provider.client(1).responses.create(model='ignored', instructions='', input='', timeout=1,
                text={'format': {'name': 'test', 'schema': {'type': 'object'}}})

    def test_mandatory_reasoning_fails_before_generation(self):
        post = self.post
        provider._models_cache.update(at=0, models=None)
        with patch.object(self.metadata, 'return_value', Mock(status_code=200, json=lambda: {'data': [
            {'id': 'example/model', 'reasoning': {'mandatory': True}}]})):
            with self.assertRaises(provider.ProviderError):
                provider.client(1).responses.create(model='ignored', instructions='', input='', timeout=1,
                    text={'format': {'name': 'test', 'schema': {'type': 'object'}}})
        post.assert_not_called()

    def test_missing_metadata_fails_before_generation(self):
        post = self.post
        with patch.object(self.metadata, 'return_value', Mock(status_code=503)):
            with self.assertRaises(provider.ProviderError):
                provider.client(1).responses.create(model='ignored', instructions='', input='', timeout=1,
                    text={'format': {'name': 'test', 'schema': {'type': 'object'}}})
        post.assert_not_called()

    def test_explicit_low_effort_allows_mandatory_reasoning_and_counts_usage(self):
        post = self.post
        post.return_value = Mock(status_code=200, json=lambda: {
            'choices': [{'finish_reason': 'stop', 'message': {'content': '{"ok":true}'}}],
            'usage': {'completion_tokens_details': {'reasoning_tokens': 7}}})
        with patch.dict('os.environ', {'OPENROUTER_REASONING_EFFORT': 'low'}), patch.object(
            self.metadata, 'return_value', Mock(status_code=200, json=lambda: {'data': [
                {'id': 'example/model', 'reasoning': {'mandatory': True, 'supported_efforts': ['low']}}]})):
            response = provider.client(1).responses.create(model='ignored', instructions='', input='', timeout=1,
                text={'format': {'name': 'test', 'schema': {'type': 'object'}}})
        self.assertEqual(post.call_args.kwargs['json']['reasoning'],
                         {'enabled': True, 'effort': 'low', 'exclude': True})
        self.assertEqual(response.usage['reasoning_tokens'], 7)
        self.assertEqual(response.reasoning_requested, 'low')

    def test_low_effort_requires_metadata_support(self):
        post = self.post
        with patch.dict('os.environ', {'OPENROUTER_REASONING_EFFORT': 'low'}):
            with self.assertRaises(provider.ProviderError):
                provider.client(1).responses.create(model='ignored', instructions='', input='', timeout=1,
                    text={'format': {'name': 'test', 'schema': {'type': 'object'}}})
        post.assert_not_called()

    def test_decisions_failures_are_traced_without_response_contents(self):
        qs = [{'name': 'q', 'type': 'predicate', 'instructions': 'test'}]
        cases = [
            (Mock(status_code=503), 'error'),
            (Mock(status_code=200, json=Mock(side_effect=ValueError('secret response'))), 'invalid'),
            (Mock(status_code=200, json=lambda: {'answers': {'q': {'type': 'refusal',
                                                                    'reason': 'secret response'}}}), 'refusal'),
        ]
        for response, status in cases:
            with self.subTest(status=status), patch.object(retrieval_llm, '_trace') as trace:
                self.post.return_value = response
                with self.assertRaises(retrieval_llm.LLMError):
                    retrieval_llm._decide('fictional', qs)
                record = trace.call_args.args[0]
                self.assertEqual(record['status'], status)
                self.assertEqual(record['api'], 'openrouter_decisions')
                self.assertNotIn('secret response', str(record))

    def test_structured_failure_trace_has_effective_route(self):
        post = self.post
        post.return_value = Mock(status_code=503)
        with patch.object(retrieval_llm, '_trace') as trace:
            with self.assertRaises(retrieval_llm.LLMError):
                retrieval_llm._structured('conversation_turn_v3', '', {}, {'type': 'object'}, max_attempts=1)
        record = trace.call_args.args[0]
        self.assertEqual(record['requested_model'], 'example/model')
        self.assertEqual(record['requested_route'], 'example/fp4')
        self.assertEqual(record['reasoning_requested'], 'disabled')
        self.assertEqual(record['status'], 'error')

    def test_decisions_conversion_and_refusal(self):
        http = self.post
        http.return_value = Mock(status_code=200, json=lambda: {'answers': {
            'is_it': {'type': 'noul', 'noul': .8},
            'pick': {'type': 'choice', 'choice': 'a', 'confidence': .9,
                     'probabilities': {'a': .9, 'b': .1}}}})
        qs = [{'name': 'is_it', 'type': 'predicate', 'instructions': 'test'},
              {'name': 'pick', 'type': 'choice', 'instructions': 'pick',
               'choices': [{'value': 'a', 'description': 'A'}, {'value': 'b', 'description': 'B'}]}]
        result = retrieval_llm._decide('fictional', qs)
        self.assertEqual(result['is_it']['probability'], .8)
        self.assertEqual(result['pick']['probabilities'], [
            {'value': 'a', 'probability': .9}, {'value': 'b', 'probability': .1},
        ])
        self.assertEqual(http.call_args.kwargs['json']['questions']['is_it']['type'], 'noul')
        http.return_value.json = lambda: {'answers': {'is_it': {'type': 'refusal'}}}
        with self.assertRaises(retrieval_llm.LLMError):
            retrieval_llm._decide('fictional', qs)
