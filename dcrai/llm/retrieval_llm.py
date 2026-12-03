"""Bounded model calls for FAQ answerability and follow-up selection."""
import json
import logging
import os
import time

from dcrai import prompts, registry
from dcrai.llm import openchat, provider
import dcrai.observability.turn_trace as turn_trace

log = logging.getLogger(__name__)
FOLLOWUP_PROMPT = prompts.get('followup/pick')
FOLLOWUP_SAME = prompts.get('followup/same')
RELEVANCE_TIERS_PROMPT = prompts.get('relevance/tiers')


class LLMError(ValueError):
    pass


def _client(settings):
    try:
        return provider.client(settings.timeout)
    except provider.ProviderError as error:
        raise LLMError(str(error)) from error


def _trace(record, started):
    """Add one model call to the open turn record (spec 02, R13). Never raises, never changes the call."""
    try:
        if turn_trace.active() is None:
            return
        record['latency_s'] = round(time.monotonic() - started, 3)
        turn_trace.add_call(json.loads(json.dumps(record, ensure_ascii=False, default=str)))
    except Exception:
        log.warning('Model call not traced', exc_info=False)


def _usage(response):
    """Token counts only; provider objects and request data never enter this metadata."""
    usage = getattr(response, 'usage', None)
    counts = {}
    for key in ('input_tokens', 'output_tokens', 'total_tokens', 'reasoning_tokens'):
        value = usage.get(key) if isinstance(usage, dict) else getattr(usage, key, None)
        if type(value) is int and value >= 0:
            counts[key] = value
    cost = usage.get('cost') if isinstance(usage, dict) else None
    if type(cost) in (int, float) and cost >= 0:
        counts['cost'] = cost
    return counts


def _model_failure(code, stage, *, attempt=0, retryable=False):
    """Expose only safe, bounded diagnostics to the request-level response guard."""
    from dcrai import reliability
    if reliability.current() is not None:
        reliability.current().last_model_failure = {
            'code': code, 'stage': stage, 'attempt': attempt, 'retryable': bool(retryable)}


def _model_succeeded():
    from dcrai import reliability
    if reliability.current() is not None:
        reliability.current().last_model_failure = None


def _structured(name, instructions, payload, schema, client=None, settings=None, max_attempts=2, validator=None):
    from dcrai import reliability
    settings = settings or openchat.Settings.from_env()
    route_info = provider.routing(name)
    with provider.model_stage(settings.timeout, max_attempts=max_attempts) as stage:
        try:
            client = client or _client(settings)
        except LLMError:
            _trace(dict(api='openrouter_chat_completions', name=name, model=settings.model,
                        status='error', error_code='configuration', failure_stage='configuration',
                        attempt=0, attempts=0, **route_info), time.monotonic())
            _model_failure('configuration', 'configuration')
            raise
        while stage.attempts < stage.maximum:
            started = time.monotonic()
            attempt = provider.consume_attempt()
            record = dict(api='openrouter_chat_completions', name=name, model=settings.model, attempt=attempt, attempts=1,
                          **route_info)
            response = None
            try:
                response = client.responses.create(
                    model=settings.model, instructions=instructions,
                    input=json.dumps(payload, ensure_ascii=False), store=False,
                    timeout=min(settings.timeout, reliability.remaining()),
                    text={'format': {'type': 'json_schema', 'name': name, 'strict': True, 'schema': schema}})
                record.update(usage=_usage(response), provider=getattr(response, 'provider', None),
                              actual_model=getattr(response, 'model', None))
                if response.status != 'completed':
                    raise provider.ProviderFailure('incomplete_output', 'envelope')
                try:
                    raw = json.loads(response.output_text)
                except (ValueError, TypeError, AttributeError):
                    raise provider.ProviderFailure('invalid_json', 'model_json', retryable=True) from None
                # OpenRouter validates at its boundary too; this also covers injected/direct clients.
                try:
                    provider._validate(raw, schema)
                except (ValueError, TypeError, KeyError, RecursionError):
                    raise provider.ProviderFailure('invalid_schema', 'schema', retryable=True) from None
                if validator is not None:
                    try:
                        raw = validator(raw)
                    except (ValueError, TypeError, AttributeError, KeyError):
                        raise provider.ProviderFailure('invalid_contract', 'semantic_contract', retryable=True) from None
                reliability.ensure_active('model_result')
                _trace(dict(record, status='ok', instructions=instructions, input=payload, output=raw), started)
                _model_succeeded()
                return raw
            except reliability.DeadlineExceeded as error:
                _trace(dict(record, status='timeout', error_code='timeout',
                            failure_stage=error.stage, retryable=False), started)
                _model_failure('timeout', error.stage, attempt=attempt)
                raise
            except provider.ProviderFailure as error:
                record.update(error.metadata)
                retry = bool(error.retryable and stage.attempts < stage.maximum and reliability.remaining() >= 5)
                _trace(dict(record, status='refusal' if error.code == 'refusal' else 'invalid'
                            if error.retryable else 'error', error_code=error.code,
                            failure_stage=error.stage, retryable=retry), started)
                _model_failure(error.code, error.stage, attempt=attempt, retryable=retry)
                if retry:
                    continue
                raise LLMError(f'{name} is temporarily unavailable') from error
            except Exception as error:
                # Do not expose exception text; it may contain provider or applicant content.
                _trace(dict(record, status='error', error_code='provider_failure',
                            failure_stage='transport', retryable=False), started)
                _model_failure('provider_failure', 'transport', attempt=attempt)
                log.warning('LLM %s failure type=%s', name, type(error).__name__)
                raise LLMError(f'{name} is temporarily unavailable') from error
        raise LLMError(f'{name} exhausted its model attempt allowance')


def _faq_for_check(c):
    """Include the full answer for candidate answerability checks."""
    answer = ' '.join(str(c.get('answer') or '').split())
    return {'id': c['id'], 'question': c['question'], **({'answer': answer} if answer else {})}


def relevance_tiers(message, candidates, client=None, settings=None, max_attempts=2, strict=False):
    """candidates: [{'id', 'question', 'answer'}]. Returns {'answers': [ids], 'related': [ids]}, best first.

    answers: the FAQ's answer contains the point asked. related: same topic and situation, but the point stays open.
    An id is in at most one list; ids the model invents are dropped.
    """
    ids = [c['id'] for c in candidates]
    if not ids:
        return {'answers': [], 'related': []}
    id_list = {'type': 'array', 'items': {'type': 'string', 'enum': ids}}
    schema = {'type': 'object', 'additionalProperties': False, 'required': ['answers', 'related', 'reason'],
              'properties': {'answers': id_list, 'related': id_list, 'reason': {'type': 'string'}}}
    def validate(raw):
        if (
            not isinstance(raw, dict) or set(raw) != {'answers', 'related', 'reason'}
            or not isinstance(raw.get('reason'), str)
            or any(not isinstance(raw.get(key), list) or any(
                not isinstance(identifier, str) or identifier not in ids for identifier in raw[key])
                   for key in ('answers', 'related'))
        ):
            raise LLMError('Invalid answerability response')
        return raw
    validation = {'validator': validate} if strict else {}
    raw = _structured('result_relevance_tiers', RELEVANCE_TIERS_PROMPT,
                      {'message': message, 'faq_questions': [_faq_for_check(c) for c in candidates]},
                      schema, client, settings, max_attempts=max_attempts, **validation)
    if strict:
        validate(raw)
    answers, related = [], []
    for i in raw.get('answers') or []:
        if i in ids and i not in answers:
            answers.append(i)
    for i in raw.get('related') or []:
        if i in ids and i not in answers and i not in related:
            related.append(i)
    log.info('Relevance tiers answers=%s related=%s of=%s', answers, related, ids)
    return {'answers': answers, 'related': related}


def pick_followup(user_message, answered_question, items, client=None, settings=None):
    """items: [{'value', 'label'}] (selector choices without the application item). Returns a value or None."""
    values = [str(i['value']) for i in items]
    if not values:
        return None
    schema = {'type': 'object', 'additionalProperties': False, 'required': ['value', 'reason'],
              'properties': {'value': {'type': 'string', 'enum': values + ['none']},
                             'reason': {'type': 'string'}}}
    raw = _structured('followup_pick', FOLLOWUP_PROMPT,
                      {'user_message': user_message, 'answered_faq_question': answered_question,
                       'items': [{'value': str(i['value']), 'faq_question': i['label']} for i in items]},
                      schema, client, settings)
    value = raw.get('value')
    log.info('Follow-up pick=%s', value)
    return value if value in values else None


def _validated_decision_answers(data, questions):
    import math
    if not isinstance(data, dict) or not isinstance(data.get('answers'), dict):
        raise provider.ProviderFailure('invalid_schema', 'schema', retryable=True)
    answers = data['answers']
    if set(answers) != {q['name'] for q in questions}:
        raise provider.ProviderFailure('invalid_schema', 'schema', retryable=True)
    found = {}
    def probability(value):
        return type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 1
    for question in questions:
        answer = answers[question['name']]
        if isinstance(answer, dict) and answer.get('type') == 'refusal':
            raise provider.ProviderFailure('refusal', 'refusal')
        expected = 'noul' if question['type'] == 'predicate' else 'choice'
        if not isinstance(answer, dict) or answer.get('type') != expected:
            raise provider.ProviderFailure('invalid_schema', 'schema', retryable=True)
        if expected == 'noul':
            if not probability(answer.get('noul')):
                raise provider.ProviderFailure('invalid_schema', 'schema', retryable=True)
            found[question['name']] = {'type': 'predicate', 'probability': answer['noul']}
        else:
            choices = {choice['value'] for choice in question['choices']}
            probabilities, confidence = answer.get('probabilities'), answer.get('confidence')
            if (answer.get('choice') not in choices or not isinstance(probabilities, dict)
                    or set(probabilities) != choices or not all(probability(p) for p in probabilities.values())
                    or not probability(confidence)):
                raise provider.ProviderFailure('invalid_schema', 'schema', retryable=True)
            found[question['name']] = {
                'type': 'choice', 'choice': answer['choice'], 'confidence': confidence,
                'probabilities': [{'value': key, 'probability': value} for key, value in probabilities.items()]}
    return found


def _openrouter_decide_reliable(evidence, questions):
    from dcrai import reliability
    typed = {}
    for question in questions:
        if question['type'] == 'predicate':
            typed[question['name']] = {'type': 'noul', 'instructions': question['instructions']}
        elif question['type'] == 'choice':
            typed[question['name']] = {'type': 'choice', 'instructions': question['instructions'],
                                      'criteria': {c['value']: c['description'] for c in question['choices']}}
        else:
            raise LLMError('Unsupported Decisions question')
    timeout = registry.get('DECISIONS_TIMEOUT_SECONDS')
    model, route = registry.get('OPENROUTER_DECISIONS_MODEL'), registry.get('OPENROUTER_DECISIONS_PROVIDER')
    body = {'model': model, 'state': evidence, 'questions': typed}
    if route:
        body['provider'] = {'only': [route]}
    with provider.model_stage(timeout) as stage:
        started = time.monotonic()
        call = dict(api='openrouter_decisions', model=model, requested_model=model,
                    requested_route=route or None, name='+'.join(typed), attempts=1)
        try:
            call['attempt'] = provider.consume_attempt()
            key = os.getenv('OPENROUTER_API_KEY')
            if not key:
                raise provider.ProviderFailure('configuration', 'configuration')
            response = provider._request('POST', 'https://openrouter.ai/api/alpha/decisions',
                                         headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'},
                                         json=body, timeout=min(timeout, reliability.remaining()), stage='decisions')
            if response.status_code != 200:
                raise provider.ProviderFailure('http_status', 'http', metadata={'http_status': response.status_code})
            try:
                data = response.json()
            except (ValueError, TypeError):
                raise provider.ProviderFailure('invalid_json', 'envelope_json', retryable=True) from None
            call.update(provider.response_metadata(data))
            found = _validated_decision_answers(data, questions)
            reliability.ensure_active('decisions_result')
            _trace(dict(call, status='ok'), started)
            _model_succeeded()
            return found
        except reliability.DeadlineExceeded as error:
            _trace(dict(call, status='timeout', error_code='timeout', failure_stage=error.stage,
                        retryable=False), started)
            _model_failure('timeout', error.stage, attempt=call.get('attempt', 0))
            raise
        except reliability.TransportError as error:
            _trace(dict(call, status='error', error_code=error.code, failure_stage=error.stage,
                        retryable=False), started)
            _model_failure(error.code, error.stage, attempt=call.get('attempt', 0))
            failure = LLMError('OpenRouter Decisions is temporarily unavailable')
            failure.fallback_allowed = False
            raise failure from None
        except provider.ProviderFailure as error:
            call.update(error.metadata)
            retry = bool(error.retryable and stage.attempts < stage.maximum and reliability.remaining() >= 5)
            _trace(dict(call, status='refusal' if error.code == 'refusal' else 'invalid'
                        if error.retryable else 'error', error_code=error.code, failure_stage=error.stage,
                        retryable=retry), started)
            _model_failure(error.code, error.stage, attempt=call.get('attempt', 0),
                           retryable=retry)
            failure = LLMError('OpenRouter Decisions is temporarily unavailable')
            failure.fallback_allowed = retry
            failure.error_code = error.code
            failure.failure_stage = error.stage
            raise failure from error


def _decide(evidence, questions):
    """Classify via the bounded OpenRouter Decisions transport."""
    return _openrouter_decide_reliable(evidence, questions)


def pick_followup_decisions(user_message, answered_question, items):
    if not items:
        return None
    questions = [{'type': 'predicate', 'name': f'same_{i}',
                  'instructions': FOLLOWUP_SAME + ' ' + item['label']} for i, item in enumerate(items)]
    found = _decide('Answered FAQ: ' + answered_question, questions)
    scored = sorted(((float(found[f'same_{i}'].get('probability') or 0), str(item['value']))
                     for i, item in enumerate(items)), reverse=True)
    log.info('Follow-up(decisions) best=%s p=%.2f', scored[0][1], scored[0][0])
    return scored[0][1] if scored[0][0] >= registry.get('DECISIONS_FOLLOWUP_MIN') else None
