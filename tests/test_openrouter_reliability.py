"""Offline provider contracts: no model/network calls or credentials."""
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from dcrai import reliability
from dcrai.llm import openchat, provider, retrieval_llm


SCHEMA = {'type': 'object', 'required': ['ok'], 'additionalProperties': False,
          'properties': {'ok': {'type': 'boolean'}}}


def response(content='{"ok":true}', *, refusal=None, reasoning=0):
    return Mock(status_code=200, json=lambda: {
        'model': 'pinned/model', 'provider': 'Example',
        'choices': [{'finish_reason': 'stop', 'message': {'content': content, 'refusal': refusal}}],
        'usage': {'prompt_tokens': 10, 'completion_tokens': 3, 'total_tokens': 13,
                  'completion_tokens_details': {'reasoning_tokens': reasoning}, 'cost': 0.001}})


class OpenRouterReliabilityTests(unittest.TestCase):
    def test_field_interpretation_logs_omit_the_applicant_reply_and_value(self):
        client = SimpleNamespace(responses=SimpleNamespace(create=Mock(return_value=SimpleNamespace(
            status='completed', output_text='{"understood":true,"value":731.25,"explanation":"fixture"}',
        ))))
        with self.assertLogs('dcrai.llm.openchat', level='INFO') as logs:
            understood, value, _ = openchat.interpret('fictional-private-reply', 'fictional-private-question',
                                                    'number', client=client)
        self.assertTrue(understood)
        self.assertEqual(value, 731.25)
        text = '\n'.join(logs.output)
        for private in ('fictional-private-reply', 'fictional-private-question', '731.25'):
            self.assertNotIn(private, text)

    def test_standalone_field_call_shares_one_metadata_and_generation_deadline(self):
        adapter = provider._OpenRouterResponses()

        def bounded(**kwargs):
            self.assertGreater(reliability.remaining(), 0)
            self.assertLessEqual(reliability.remaining(), 4)
            return 'fixture'

        with patch.object(adapter, '_create_reliable', side_effect=bounded):
            result = adapter.create(model='fixture', instructions='fixture', input='{}', text={}, timeout=4)
        self.assertEqual(result, 'fixture')

    def setUp(self):
        env = patch.dict('os.environ', {'LLM_PROVIDER': 'openrouter',
                         'CONVERSATION_MODEL_MAX_ATTEMPTS': '2', 'OPENROUTER_API_KEY': 'fictional-key',
                         'OPENROUTER_MODEL': 'example/model', 'OPENROUTER_PROVIDER': 'example/route',
                         'OPENROUTER_REASONING_EFFORT': 'none',
                         'OPENROUTER_CONVERSATION_MODEL': '', 'OPENROUTER_CONVERSATION_PROVIDER': '',
                         'OPENROUTER_CONVERSATION_REASONING_EFFORT': '',
                         'OPENROUTER_DECISIONS_MODEL': 'example/decisions',
                         'OPENROUTER_DECISIONS_PROVIDER': 'example/route'}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        provider._models_cache.update(at=time.monotonic(), models={
            'example/model': {'reasoning': {'mandatory': False}}})
        self.addCleanup(lambda: provider._models_cache.update(at=0, models=None))
        self.settings = openchat.Settings(timeout=10)

    def run_responses(self, responses, *, validator=None):
        with patch.object(provider, '_request', side_effect=responses) as network, \
                patch.object(retrieval_llm, '_trace') as trace, reliability.TurnDeadline():
            result = retrieval_llm._structured('conversation_turn_v3', 'instructions', {'fictional': True},
                                                SCHEMA, settings=self.settings, validator=validator)
        return result, network, [call.args[0] for call in trace.call_args_list]

    def test_one_retry_recovers_model_json_and_preserves_rejected_usage(self):
        result, network, records = self.run_responses([response('not json'), response()])
        self.assertEqual(result, {'ok': True})
        self.assertEqual(network.call_count, 2)
        self.assertEqual([r['attempt'] for r in records], [1, 2])
        self.assertEqual(records[0]['failure_stage'], 'model_json')
        self.assertEqual(records[0]['usage']['cost'], .001)
        self.assertEqual(records[0]['actual_model'], 'pinned/model')
        self.assertNotIn('input', records[0])
        body = network.call_args.kwargs['json']
        self.assertEqual(body['provider']['only'], ['example/route'])
        self.assertFalse(body['provider']['allow_fallbacks'])
        self.assertFalse(body['reasoning']['enabled'])

    def test_model_json_shape_diagnostics_never_include_content(self):
        secret = '{"private":"fictional-secret", broken}'
        _, _, records = self.run_responses([response(secret), response()])
        failure = records[0]
        self.assertEqual(failure['finish_reason'], 'stop')
        self.assertEqual(failure['choices_type'], 'list')
        self.assertEqual(failure['choices_count'], 1)
        self.assertEqual(failure['content_length'], len(secret))
        self.assertEqual(failure['content_shape'], 'object')
        self.assertEqual(failure['parse_error_category'], 'expected_property')
        self.assertIsInstance(failure['parse_position'], int)
        self.assertNotIn('fictional-secret', str(failure))
        self.assertNotIn(secret, str(failure))

    def test_envelope_shape_and_finish_reason_are_bounded_and_nonretryable(self):
        cases = [({'choices': 'private-key'}, 'invalid_envelope', 'other', None),
                 ({'choices': []}, 'invalid_envelope', 'list', None),
                 ({'choices': [{'finish_reason': 'length', 'message': {'content': 'private-user-text',
                              'reasoning': 'private-reasoning'}}]}, 'incomplete_output', 'list', 'length'),
                 ({'choices': [{'finish_reason': 'private-key', 'message': {'content': 'private-user-text'}}]},
                  'incomplete_output', 'list', 'unknown')]
        for envelope, code, shape, finish in cases:
            with self.subTest(code=code, shape=shape, finish=finish), \
                    patch.object(provider, '_request', return_value=Mock(status_code=200, json=lambda: envelope)) as network, \
                    patch.object(retrieval_llm, '_trace') as trace, reliability.TurnDeadline():
                with self.assertRaises(retrieval_llm.LLMError):
                    retrieval_llm._structured('x', '', {}, SCHEMA, settings=self.settings)
                record = trace.call_args.args[0]
                self.assertEqual(record['error_code'], code)
                self.assertEqual(record['choices_type'], shape)
                self.assertEqual(record.get('finish_reason'), finish)
                self.assertFalse(record['retryable'])
                self.assertEqual(network.call_count, 1)
                for private in ('private-key', 'private-user-text', 'private-reasoning'):
                    self.assertNotIn(private, str(record))

    def test_envelope_json_failure_is_distinct_and_sanitized(self):
        broken = Mock(status_code=200, json=Mock(side_effect=ValueError('private response body')))
        _, _, records = self.run_responses([broken, response()])
        self.assertEqual(records[0]['failure_stage'], 'envelope_json')
        self.assertNotIn('private response body', str(records))

    def test_schema_failure_retries_without_coercing_value(self):
        _, network, records = self.run_responses([response('{"ok":"yes"}'), response()])
        self.assertEqual(network.call_count, 2)
        self.assertEqual(records[0]['failure_stage'], 'schema')

    def test_semantic_validator_uses_same_attempt_budget(self):
        validator = Mock(side_effect=[retrieval_llm.LLMError('private semantic evidence'), {'clean': True}])
        result, network, records = self.run_responses([response(), response()], validator=validator)
        self.assertEqual(result, {'clean': True})
        self.assertEqual(network.call_count, 2)
        self.assertEqual(records[0]['failure_stage'], 'semantic_contract')
        self.assertNotIn('private semantic evidence', str(records))

    def test_two_invalid_attempts_do_not_start_a_third(self):
        with patch.object(provider, '_request', return_value=response('bad')) as network, \
                patch.object(retrieval_llm, '_trace') as trace, reliability.TurnDeadline():
            with self.assertRaises(retrieval_llm.LLMError):
                retrieval_llm._structured('x', '', {}, SCHEMA, settings=self.settings)
        self.assertEqual(network.call_count, 2)
        self.assertEqual(len(trace.call_args_list), 2)
        self.assertFalse(trace.call_args_list[-1].args[0]['retryable'])

    def test_refusal_reasoning_and_http_errors_never_retry(self):
        cases = [(response(refusal='private refusal'), 'refusal'),
                 (response(reasoning=4), 'reasoning_policy'),
                 (Mock(status_code=401), 'http'), (Mock(status_code=503), 'http')]
        for value, expected in cases:
            with self.subTest(expected=expected), patch.object(provider, '_request', return_value=value) as network, \
                    patch.object(retrieval_llm, '_trace') as trace, reliability.TurnDeadline():
                with self.assertRaises(retrieval_llm.LLMError):
                    retrieval_llm._structured('x', '', {}, SCHEMA, settings=self.settings)
                self.assertEqual(network.call_count, 1)
                record = trace.call_args.args[0]
                self.assertEqual(record['failure_stage'], expected)
                self.assertFalse(record['retryable'])
                self.assertNotIn('private refusal', str(record))
                if expected == 'reasoning_policy':
                    self.assertEqual(record['usage']['reasoning_tokens'], 4)

    def test_less_than_five_seconds_remaining_prevents_retry(self):
        with patch.object(provider, '_request', return_value=response('bad')) as network, \
                patch.object(reliability, 'remaining', return_value=4.), reliability.TurnDeadline():
            with self.assertRaises(retrieval_llm.LLMError):
                retrieval_llm._structured('x', '', {}, SCHEMA, settings=self.settings)
        self.assertEqual(network.call_count, 1)

    def test_deadline_is_not_wrapped_or_retried(self):
        with patch.object(provider, '_request', side_effect=reliability.DeadlineExceeded('generation')) as network, \
                patch.object(retrieval_llm, '_trace') as trace, reliability.TurnDeadline():
            with self.assertRaises(reliability.DeadlineExceeded):
                retrieval_llm._structured('x', '', {}, SCHEMA, settings=self.settings)
        self.assertEqual(network.call_count, 1)
        self.assertEqual(trace.call_args.args[0]['status'], 'timeout')

    def test_metadata_is_classified_separately_and_blocks_paid_request(self):
        provider._models_cache.update(at=0, models=None)
        with patch.object(provider, '_request', return_value=Mock(status_code=503)) as network, \
                patch.object(retrieval_llm, '_trace') as trace, reliability.TurnDeadline():
            with self.assertRaises(retrieval_llm.LLMError):
                retrieval_llm._structured('x', '', {}, SCHEMA, settings=self.settings)
        self.assertEqual(network.call_count, 1)
        self.assertEqual(network.call_args.args[0], 'GET')
        self.assertEqual(trace.call_args.args[0]['failure_stage'], 'metadata')

    def test_decisions_and_generation_fallback_share_two_attempts(self):
        questions = [{'name': 'q', 'type': 'predicate', 'instructions': 'fictional'}]
        malformed = Mock(status_code=200, json=lambda: {'answers': {}, 'usage': {'cost': .002}})
        with patch.object(provider, '_request', side_effect=[malformed, response('bad')]) as network, \
                patch.object(retrieval_llm, '_trace') as trace, reliability.TurnDeadline(), provider.model_stage(10):
            with self.assertRaises(retrieval_llm.LLMError) as failure:
                retrieval_llm._decide('fictional', questions)
            self.assertTrue(failure.exception.fallback_allowed)
            with self.assertRaises(retrieval_llm.LLMError):
                retrieval_llm._structured('x', '', {}, SCHEMA, settings=self.settings)
        self.assertEqual(network.call_count, 2)
        records = [call.args[0] for call in trace.call_args_list]
        self.assertEqual([r['attempt'] for r in records], [1, 2])
        self.assertEqual(records[0]['usage']['cost'], .002)

    def test_decisions_refusal_forbids_generation_fallback(self):
        questions = [{'name': 'q', 'type': 'predicate', 'instructions': 'fictional'}]
        refused = Mock(status_code=200, json=lambda: {
            'answers': {'q': {'type': 'refusal', 'reason': 'private refusal'}}, 'usage': {'input_tokens': 8}})
        with patch.object(provider, '_request', return_value=refused), \
                patch.object(retrieval_llm, '_trace') as trace, reliability.TurnDeadline():
            with self.assertRaises(retrieval_llm.LLMError) as failure:
                retrieval_llm._decide('fictional', questions)
        self.assertFalse(failure.exception.fallback_allowed)
        self.assertEqual(trace.call_args.args[0]['failure_stage'], 'refusal')
        self.assertEqual(trace.call_args.args[0]['usage']['input_tokens'], 8)

    def test_single_attempt_model_budget_is_respected(self):
        client = SimpleNamespace(responses=SimpleNamespace(create=Mock(return_value=SimpleNamespace(
            status='completed', output_text='{"ok":true}', usage={}))))
        result = retrieval_llm._structured('x', '', {}, SCHEMA, client=client, max_attempts=1)
        self.assertEqual(result, {'ok': True})
        self.assertEqual(client.responses.create.call_count, 1)

    def test_failure_diagnostic_is_safe_and_successful_retry_clears_it(self):
        with patch.object(provider, '_request', return_value=response(refusal='private refusal')), \
                reliability.TurnDeadline() as turn:
            with self.assertRaises(retrieval_llm.LLMError):
                retrieval_llm._structured('x', '', {}, SCHEMA, settings=self.settings)
            self.assertEqual(turn.last_model_failure, {
                'code': 'refusal', 'stage': 'refusal', 'attempt': 1, 'retryable': False})
            with patch.object(provider, '_request', side_effect=[response('bad'), response()]):
                retrieval_llm._structured('x', '', {}, SCHEMA, settings=self.settings)
            self.assertIsNone(turn.last_model_failure)

    def test_decisions_reject_nonfinite_or_unrequested_probabilities(self):
        questions = [{'name': 'q', 'type': 'choice', 'instructions': 'fictional',
                      'choices': [{'value': 'a', 'description': 'A'}, {'value': 'b', 'description': 'B'}]}]
        for probabilities in ({'a': float('nan'), 'b': .5}, {'a': .5, 'other': .5}, {'a': True, 'b': .5}):
            data = {'answers': {'q': {'type': 'choice', 'choice': 'a', 'confidence': .8,
                                       'probabilities': probabilities}}}
            with self.subTest(probabilities=probabilities), self.assertRaises(provider.ProviderFailure):
                retrieval_llm._validated_decision_answers(data, questions)

    def test_invalid_usage_values_never_enter_safe_metadata(self):
        result = provider.response_metadata({'model': 'pinned/model', 'provider': 'Example',
            'usage': {'prompt_tokens': True, 'completion_tokens': -1, 'total_tokens': float('inf'),
                      'completion_tokens_details': {'reasoning_tokens': 'secret'}, 'cost': float('nan')}})
        self.assertEqual(result, {'actual_model': 'pinned/model', 'provider': 'Example', 'usage': {}})

    def test_metadata_and_retry_share_original_operation_deadline(self):
        provider._models_cache.update(at=0, models=None)
        clock = [1000.]
        budgets = []
        def request(method, *_args, **_kwargs):
            budgets.append((method, reliability.remaining()))
            clock[0] += 2
            if method == 'GET':
                return Mock(status_code=200, json=lambda: {'data': [
                    {'id': 'example/model', 'reasoning': {'mandatory': False}}]})
            return response('bad') if len(budgets) == 2 else response()
        with patch('time.monotonic', side_effect=lambda: clock[0]), \
                patch.object(provider, '_request', side_effect=request), reliability.TurnDeadline():
            result = retrieval_llm._structured('x', '', {}, SCHEMA, settings=self.settings)
        self.assertEqual(result, {'ok': True})
        self.assertEqual(budgets, [('GET', 10.), ('POST', 8.), ('POST', 6.)])

    def test_strict_answerability_retry_rejects_unoffered_id(self):
        candidates = [{'id': 'FAQ_FICTIONAL', 'question': 'Fictional question?', 'answer': 'Fictional answer.'}]
        invalid = response('{"answers":["UNREQUESTED"],"related":[],"reason":"fictional"}')
        valid = response('{"answers":["FAQ_FICTIONAL"],"related":[],"reason":"fictional"}')
        with patch.object(provider, '_request', side_effect=[invalid, valid]) as network, \
                patch.object(retrieval_llm, '_trace') as trace, reliability.TurnDeadline():
            result = retrieval_llm.relevance_tiers('Fictional question?', candidates,
                                                  settings=self.settings, strict=True)
        self.assertEqual(result, {'answers': ['FAQ_FICTIONAL'], 'related': []})
        self.assertEqual(network.call_count, 2)
        self.assertEqual(trace.call_args_list[0].args[0]['failure_stage'], 'schema')
