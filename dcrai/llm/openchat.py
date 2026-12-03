"""Application field interpretation and shared model settings."""
import json
import logging
import math
import time
from dataclasses import dataclass

from dcrai import prompts, registry
from dcrai.llm import provider

log = logging.getLogger(__name__)
# Transport debug logs may contain request bodies and headers; use our audit log.
logging.getLogger('httpx').setLevel(logging.WARNING)
logging.getLogger('httpcore').setLevel(logging.WARNING)


class MatchError(ValueError):
    pass


@dataclass(frozen=True)
class Settings:
    model: str = 'openai/gpt-6-luna'
    single: float = .80
    minimum: float = .50
    margin: float = .12
    maximum: int = 3
    timeout: float = 15

    @classmethod
    def from_env(cls):
        result = cls(registry.get('FAQ_MATCH_MODEL'),
                     registry.get('FAQ_SINGLE_THRESHOLD'),
                     registry.get('FAQ_MIN_THRESHOLD'),
                     registry.get('FAQ_MARGIN_THRESHOLD'),
                     registry.get('FAQ_MAX_CANDIDATES'),
                     registry.get('FAQ_MATCH_TIMEOUT_SECONDS'))
        if not (0 <= result.minimum <= result.single <= 1 and
                0 <= result.margin <= 1 and 1 <= result.maximum <= 3 and
                math.isfinite(result.timeout) and result.timeout > 0 and result.model):
            raise MatchError('Invalid FAQ matcher configuration')
        return result


INTERPRET_PROMPT = prompts.get('forms/interpret')


def interpret(message, question, kind, options=None, context=None, client=None, settings=None):
    """Turn free text into a field value. Returns (understood, value, explanation).

    This does not see the FAQ catalogue or return answer content.
    """
    settings = settings or Settings.from_env()
    if kind not in ('number', 'integer', 'choice', 'choices'):
        raise MatchError('Unsupported field kind for interpretation')
    values = [o['value'] for o in (options or [])]
    if kind in ('choice', 'choices') and not values:
        raise MatchError('Choice interpretation needs options')
    payload = {'reply': message, 'question': question, 'field_kind': kind,
               'earlier_answers': context or [],
               'options': [{'value': o['value'], 'label': o['label']} for o in (options or [])]}
    if client is None:
        try:
            client = provider.client(settings.timeout)
        except provider.ProviderError as error:
            raise MatchError(str(error)) from error
    value_schema = ({'type': ['string', 'null'], 'enum': values + [None]} if kind == 'choice'
                    else {'type': ['array', 'null'], 'items': {'type': 'string', 'enum': values}}
                    if kind == 'choices' else {'type': ['number', 'null']})
    schema = {'type': 'object', 'additionalProperties': False,
              'required': ['understood', 'value', 'explanation'],
              'properties': {'understood': {'type': 'boolean'}, 'value': value_schema,
                             'explanation': {'type': 'string'}}}
    started = time.monotonic()
    log.info('Interpret kind=%s', kind)
    try:
        response = client.responses.create(
            model=settings.model, instructions=INTERPRET_PROMPT,
            input=json.dumps(payload, ensure_ascii=False), store=False,
            timeout=settings.timeout,
            text={'format': {'type': 'json_schema', 'name': 'field_interpretation',
                             'strict': True, 'schema': schema}})
        if response.status != 'completed':
            raise MatchError('Incomplete provider output')
        raw = json.loads(response.output_text)
        log.info('Interpret provider=%s actual_model=%s usage=%s', getattr(response, 'provider', None),
                 getattr(response, 'model', None), getattr(response, 'usage', None))
    except MatchError:
        raise
    except Exception as error:
        log.warning('Interpret failure type=%s latency=%.3f', type(error).__name__, time.monotonic() - started)
        raise MatchError('Interpretation is temporarily unavailable') from error
    understood = bool(raw.get('understood')) and raw.get('value') is not None
    if understood and kind == 'choice' and raw['value'] not in values:
        understood = False
    if understood and kind == 'choices':
        picked = raw['value'] if isinstance(raw['value'], list) else []
        if not picked or any(p not in values for p in picked):
            understood = False
    if understood and kind == 'integer':
        number = raw['value']
        if float(number) != int(number):
            understood = False
    log.info('Interpret understood=%s kind=%s latency=%.3f',
             understood, kind, time.monotonic() - started)
    return understood, raw.get('value'), str(raw.get('explanation') or '')
