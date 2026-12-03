"""Provider boundary for structured generation; never log provider response bodies."""
import json
import logging
import math
import os
import time
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from types import SimpleNamespace

from dcrai import registry


log = logging.getLogger(__name__)


class ProviderError(ValueError):
    pass


class ProviderFailure(ProviderError):
    """A classified failure carrying diagnostics, never a response body."""

    def __init__(self, code, stage, *, retryable=False, metadata=None):
        super().__init__('Model request failed: ' + code)
        self.code = code
        self.stage = stage
        self.retryable = retryable
        self.metadata = dict(metadata or {})


@dataclass
class ModelStage:
    maximum: int
    attempts: int = 0


_model_stage = ContextVar('model_stage', default=None)


@contextmanager
def model_stage(timeout, max_attempts=None):
    """Share one deadline and attempt allowance with nested/fallback calls."""
    from dcrai import reliability
    existing = _model_stage.get()
    if existing is not None:
        yield existing
        return
    maximum = min(2, max(1, int(max_attempts or registry.get('CONVERSATION_MODEL_MAX_ATTEMPTS'))))
    stage = ModelStage(maximum)
    token = _model_stage.set(stage)
    try:
        with reliability.operation(timeout, stage='model'):
            yield stage
    finally:
        _model_stage.reset(token)


def consume_attempt():
    from dcrai import reliability
    reliability.ensure_active('model_attempt')
    stage = _model_stage.get()
    if stage is not None:
        if stage.attempts >= stage.maximum:
            raise ProviderFailure('attempt_limit', 'attempt')
        stage.attempts += 1
        return stage.attempts
    return 1


def _request(method, url, *, timeout, stage, body_limit=1024 * 1024, **kwargs):
    """OpenRouter network work uses the cancellable transport."""
    from dcrai import reliability
    return reliability.request(method, url, timeout=timeout, stage=stage,
                               body_limit=body_limit, **kwargs)


def usage_counts(data):
    usage = data.get('usage') if isinstance(data, dict) else None
    if not isinstance(usage, dict):
        return {}
    counts = {}
    for target, source in (('input_tokens', 'prompt_tokens'), ('output_tokens', 'completion_tokens'),
                           ('total_tokens', 'total_tokens')):
        value = usage.get(source, usage.get(target))
        if type(value) is int and value >= 0:
            counts[target] = value
    details = usage.get('completion_tokens_details')
    value = details.get('reasoning_tokens') if isinstance(details, dict) else usage.get('reasoning_tokens')
    if type(value) is int and value >= 0:
        counts['reasoning_tokens'] = value
    value = usage.get('cost')
    if type(value) in (int, float) and math.isfinite(value) and value >= 0:
        counts['cost'] = value
    return counts


def _response_shape(data):
    """Return bounded structural metadata without provider text or reasoning."""
    if not isinstance(data, dict):
        return {'choices_type': 'unavailable'}
    choices = data.get('choices')
    if not isinstance(choices, list):
        return {'choices_type': 'missing' if choices is None else 'other'}
    result = {'choices_type': 'list', 'choices_count': len(choices)}
    if len(choices) != 1 or not isinstance(choices[0], dict):
        return result
    choice = choices[0]
    reason = choice.get('finish_reason')
    result['finish_reason'] = reason if isinstance(reason, str) and reason in {
        'stop', 'length', 'tool_calls', 'content_filter', 'refusal'} else 'unknown'
    message = choice.get('message')
    content = message.get('content') if isinstance(message, dict) else None
    if isinstance(content, str):
        result['content_length'] = len(content)
        prefix = content.lstrip()
        result['content_shape'] = ('object' if prefix.startswith('{') else
                                   'array' if prefix.startswith('[') else
                                   'fenced' if prefix.startswith('```') else 'other')
    return result


def _json_error_category(error):
    """Map standard decoder messages to an enum; never retain the exception text."""
    return {
        'Expecting value': 'expected_value',
        'Expecting property name enclosed in double quotes': 'expected_property',
        "Expecting ':' delimiter": 'expected_colon',
        "Expecting ',' delimiter": 'expected_comma',
        'Extra data': 'extra_data',
        'Unterminated string starting at': 'unterminated_string',
        r'Invalid \escape': 'invalid_escape',
        'Invalid control character at': 'invalid_control_character',
    }.get(error.msg, 'other')


def response_metadata(data):
    result = {'usage': usage_counts(data)}
    if isinstance(data, dict):
        for source, target in (('model', 'actual_model'), ('provider', 'provider')):
            if isinstance(data.get(source), str):
                result[target] = data[source][:200]
    return result


def configured():
    return bool(os.getenv('OPENROUTER_API_KEY'))


def _validate(value, schema):
    types = schema.get('type')
    types = types if isinstance(types, list) else [types]
    checks = {'object': lambda x: isinstance(x, dict), 'array': lambda x: isinstance(x, list),
              'string': lambda x: isinstance(x, str), 'null': lambda x: x is None,
              'boolean': lambda x: type(x) is bool,
              'integer': lambda x: type(x) is int,
              'number': lambda x: type(x) in (int, float) and math.isfinite(x)}
    if types != [None] and not any(checks[t](value) for t in types):
        raise ProviderError('Structured output has incorrect type')
    if 'enum' in schema and value not in schema['enum']:
        raise ProviderError('Structured output outside allowed values')
    if isinstance(value, dict):
        props = schema.get('properties', {})
        if any(k not in value for k in schema.get('required', [])) or (
                schema.get('additionalProperties') is False and any(k not in props for k in value)):
            raise ProviderError('Structured output has incorrect fields')
        for k, v in value.items():
            if k in props:
                _validate(v, props[k])
    elif isinstance(value, list):
        if len(value) < schema.get('minItems', 0) or len(value) > schema.get('maxItems', float('inf')):
            raise ProviderError('Structured output has incorrect length')
        for item in value:
            _validate(item, schema.get('items', {}))
    elif type(value) in (int, float):
        if value < schema.get('minimum', -float('inf')) or value > schema.get('maximum', float('inf')):
            raise ProviderError('Structured output outside allowed range')


_models_cache = {'at': 0, 'models': None}
_models_lock = threading.Lock()


def _check_reasoning_policy_reliable(model, timeout, effort):
    from dcrai import reliability
    if effort not in ('none', 'low'):
        raise ProviderFailure('reasoning_policy', 'reasoning_policy')
    reliability.ensure_active('metadata')
    acquired = _models_lock.acquire(timeout=max(0, min(10, reliability.remaining())))
    if not acquired:
        reliability.ensure_active('metadata')
        raise ProviderFailure('metadata_busy', 'metadata')
    try:
        now = time.monotonic()
        models = _models_cache['models']
        if models is None or now - _models_cache['at'] >= 300:
            try:
                response = _request('GET', 'https://openrouter.ai/api/v1/models',
                                    timeout=min(timeout, 10), stage='metadata', body_limit=16 * 1024 * 1024)
                if response.status_code != 200:
                    raise ProviderFailure('metadata_http', 'metadata',
                                          metadata={'http_status': response.status_code})
                data = response.json()
                rows = data.get('data') if isinstance(data, dict) else None
                if not isinstance(rows, list):
                    raise ProviderFailure('metadata_json', 'metadata')
                models = {row['id']: row for row in rows
                          if isinstance(row, dict) and isinstance(row.get('id'), str)}
            except reliability.DeadlineExceeded:
                raise
            except ProviderFailure:
                raise
            except (ValueError, TypeError, KeyError):
                raise ProviderFailure('metadata_json', 'metadata') from None
            except reliability.TransportError as error:
                raise ProviderFailure(error.code, 'metadata') from None
            reliability.ensure_active('metadata')
            _models_cache.update(at=time.monotonic(), models=models)
        record = models.get(model)
    finally:
        _models_lock.release()
    if not isinstance(record, dict) or record.get('alias_target'):
        raise ProviderFailure('metadata_model_missing', 'metadata')
    reasoning = record.get('reasoning')
    if effort == 'low':
        if (not isinstance(reasoning, dict) or not isinstance(reasoning.get('supported_efforts'), list)
                or 'low' not in reasoning['supported_efforts']):
            raise ProviderFailure('reasoning_policy', 'reasoning_policy')
    elif reasoning is None:
        parameters = record.get('supported_parameters')
        if not isinstance(parameters, list) or any(p in parameters for p in (
                'reasoning', 'reasoning_effort', 'include_reasoning')):
            raise ProviderFailure('reasoning_policy', 'reasoning_policy')
    elif not isinstance(reasoning, dict) or reasoning.get('mandatory') is not False:
        raise ProviderFailure('reasoning_policy', 'reasoning_policy')


def routing(name):
    """Return the supported release's global OpenRouter route without secrets."""
    effort = registry.get('OPENROUTER_REASONING_EFFORT')
    return {'requested_model': registry.get('OPENROUTER_MODEL'),
            'requested_route': registry.get('OPENROUTER_PROVIDER'),
            'reasoning_requested': 'disabled' if effort == 'none' else effort}


class _OpenRouterResponses:
    def create(self, *, model, instructions, input, text, timeout, **kwargs):
        with model_stage(timeout):
            return self._create_reliable(instructions=instructions, input=input, text=text, timeout=timeout)

    def _create_reliable(self, *, instructions, input, text, timeout):
        from dcrai import reliability
        fmt = text['format']
        route = routing(fmt['name'])
        selected_model, only = route['requested_model'], route['requested_route']
        if not selected_model or not only:
            raise ProviderFailure('configuration', 'configuration')
        effort = 'none' if route['reasoning_requested'] == 'disabled' else route['reasoning_requested']
        _check_reasoning_policy_reliable(selected_model, timeout, effort)
        body = {'model': selected_model,
                'messages': [{'role': 'system', 'content': instructions}, {'role': 'user', 'content': input}],
                'response_format': {'type': 'json_schema', 'json_schema': {
                    'name': fmt['name'], 'strict': True, 'schema': fmt['schema']}},
                'provider': {'only': [only], 'allow_fallbacks': False, 'require_parameters': True},
                'reasoning': ({'enabled': False, 'exclude': True} if effort == 'none' else
                              {'enabled': True, 'effort': 'low', 'exclude': True})}
        try:
            response = _request('POST', 'https://openrouter.ai/api/v1/chat/completions',
                                headers={'Authorization': 'Bearer ' + os.environ['OPENROUTER_API_KEY'],
                                         'Content-Type': 'application/json'}, json=body,
                                timeout=timeout, stage='generation')
        except reliability.DeadlineExceeded:
            raise
        except reliability.TransportError as error:
            raise ProviderFailure(error.code, error.stage) from None
        if response.status_code != 200:
            raise ProviderFailure('http_status', 'http', metadata={'http_status': response.status_code})
        try:
            data = response.json()
        except (ValueError, TypeError):
            raise ProviderFailure('invalid_json', 'envelope_json', retryable=True) from None
        metadata = response_metadata(data)
        metadata.update(_response_shape(data))
        reliability.ensure_active('envelope_json')
        if not isinstance(data, dict):
            raise ProviderFailure('invalid_envelope', 'envelope_json', retryable=True, metadata=metadata)
        if data.get('error') is not None:
            raise ProviderFailure('provider_error', 'envelope', metadata=metadata)
        choices = data.get('choices')
        if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
            raise ProviderFailure('invalid_envelope', 'envelope', metadata=metadata)
        if choices[0].get('finish_reason') != 'stop':
            raise ProviderFailure('incomplete_output', 'envelope', metadata=metadata)
        message = choices[0].get('message')
        if not isinstance(message, dict):
            raise ProviderFailure('invalid_envelope', 'envelope_json', retryable=True, metadata=metadata)
        if message.get('refusal'):
            raise ProviderFailure('refusal', 'refusal', metadata=metadata)
        counts = metadata['usage']
        if effort == 'none' and counts.get('reasoning_tokens', 0) > 0:
            raise ProviderFailure('reasoning_policy', 'reasoning_policy', metadata=metadata)
        if not isinstance(message.get('content'), str):
            raise ProviderFailure('invalid_json', 'model_json', retryable=True, metadata=metadata)
        try:
            raw = json.loads(message['content'])
        except json.JSONDecodeError as error:
            metadata['parse_position'] = error.pos
            metadata['parse_error_category'] = _json_error_category(error)
            raise ProviderFailure('invalid_json', 'model_json', retryable=True, metadata=metadata) from None
        except (ValueError, TypeError):
            raise ProviderFailure('invalid_json', 'model_json', retryable=True, metadata=metadata) from None
        try:
            _validate(raw, fmt['schema'])
        except (ValueError, TypeError, KeyError, RecursionError):
            raise ProviderFailure('invalid_schema', 'schema', retryable=True, metadata=metadata) from None
        reliability.ensure_active('schema')
        return SimpleNamespace(status='completed', output_text=message['content'], usage=counts,
                               provider=metadata.get('provider'), model=metadata.get('actual_model'),
                               **route)


def client(timeout):
    if not configured():
        raise ProviderError('Configured LLM provider key is missing')
    return SimpleNamespace(responses=_OpenRouterResponses())
