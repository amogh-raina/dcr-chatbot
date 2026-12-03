"""The supported release's non-secret configuration and startup validation."""
import json
import logging
import os
import re
from pathlib import Path
from types import MappingProxyType

from dotenv import load_dotenv

from dcrai import registry

RELEASE_PATH = Path(__file__).resolve().parents[1] / 'config' / 'release.json'
REQUIRED_ENV = ('API_KEY', 'OPENROUTER_API_KEY', 'FAQ_API_KEY', 'DCR_GRAPH_ID',
                'DEMO_USERNAME', 'DEMO_PASSWORD_HASH')
RETRIEVAL_ENV = ('OPENROUTER_API_KEY', 'FAQ_API_KEY')
# Recognized historical switches outside the registry must not silently change a release.
RETIRED_ENV = frozenset(['BASE_LAYER_DECISIONS',
 'CONFIRM_LONE_SURVIVOR',
 'CONVERSATION_DOCUMENT_GUARD',
 'CONVERSATION_RELIABILITY_V1',
 'CONVERSATION_V2',
 'CONVERSATION_V3',
 'DECISIONS_ANSWERS_MIN',
 'DECISIONS_CONTEXT_MIN',
 'DECISIONS_DISTRESS_MIN',
 'DECISIONS_ENABLED',
 'DECISIONS_MODEL',
 'DECISIONS_RELEVANT_MIN',
 'DECISIONS_REPLY_MIN',
 'DECISIONS_TOPIC_MIN',
 'DECISIONS_TRIAGE_MIN',
 'FAQ_API_EXTRA_KEYS',
 'FOLLOWUP_SURFACE',
 'OPENROUTER_ANSWERABILITY_MODEL',
 'OPENROUTER_ANSWERABILITY_PROVIDER',
 'OPENROUTER_ANSWERABILITY_REASONING_EFFORT',
 'OPENROUTER_CONVERSATION_MODEL',
 'OPENROUTER_CONVERSATION_PROVIDER',
 'OPENROUTER_CONVERSATION_REASONING_EFFORT',
 'OPENROUTER_FORMS_MODEL',
 'OPENROUTER_FORMS_PROVIDER',
 'OPENROUTER_FORMS_REASONING_EFFORT',
 'OPENROUTER_OTHER_MODEL',
 'OPENROUTER_OTHER_PROVIDER',
 'OPENROUTER_OTHER_REASONING_EFFORT',
 'OUTCOME_MODE',
 'PANEL_CONTEXT_IN_DCR',
 'PANEL_FALLBACK_REWRITE',
 'PANEL_TRIAGE',
 'RELEVANCE_TIERS',
 'ROOT_URL',
 'TURN_CONTEXT_V1',
 'USE_LOCAL_RETRIEVER'])
log = logging.getLogger(__name__)


def _freeze(value):
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    return value


def _runtime_credentials(role):
    """The deployment launcher injects private JSON per service, never logs it."""
    raw = os.environ.get('DCR_RUNTIME_CONFIG_JSON')
    if raw is None:
        return
    allowed = set(REQUIRED_ENV if role == 'app' else RETRIEVAL_ENV) | ({'TOKEN'} if role == 'app' else set())
    try:
        values = json.loads(raw)
        if (not isinstance(values, dict) or not set(values) <= allowed
                or any(not isinstance(value, str) for value in values.values())):
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError('DCR_RUNTIME_CONFIG_JSON must contain only the documented service credential fields') from None
    for name, value in values.items():
        if name in os.environ and os.environ[name] != value:
            raise ValueError('Conflicting runtime credential source: ' + name)
        os.environ[name] = value


def activate_release(validate_secrets=False, role='app'):
    """Load and install the release before importing application runtime modules.

    With validation enabled, report obsolete environment names and missing credentials,
    never their values. TOKEN is optional and callers can fall back to API_KEY.
    """
    if role not in ('app', 'retrieval'):
        raise ValueError('Unknown release service role')
    load_dotenv()
    _runtime_credentials(role)
    data = json.loads(RELEASE_PATH.read_text(encoding='utf-8'))
    schema = {
        'release_version': str,
        'root_url': str,
        'models': {'provider': str, 'generation': str, 'generation_provider': str,
                   'reasoning': str, 'decisions': str, 'decisions_provider': str,
                   'decisions_timeout_seconds': (int, float)},
        'conversation': {'turn_timeout_seconds': (int, float), 'model_max_attempts': int},
        'retrieval': {'internal_candidates': int, 'embedding_model': str, 'embedding_provider': str},
        'ops': {'interaction_log': bool},
    }

    def check(value, expected, path):
        if isinstance(expected, dict):
            if not isinstance(value, dict) or set(value) != set(expected):
                raise ValueError(f'Invalid release fields at {path}')
            for key, kind in expected.items():
                check(value[key], kind, f'{path}.{key}')
        elif isinstance(value, bool) and expected != bool or not isinstance(value, expected):
            raise ValueError(f'Invalid release type at {path}')
        elif isinstance(value, str) and not value.strip():
            raise ValueError(f'Empty release value at {path}')

    check(data, schema, 'release')
    if not re.fullmatch(r'[1-9][0-9]*\.[0-9]+\.[0-9]+', data['release_version']):
        raise ValueError('Invalid semantic release version')
    model, conversation, retrieval = data['models'], data['conversation'], data['retrieval']
    from faq_search.embeddings import CONFIG as embedding_config
    if (retrieval['embedding_model'] != embedding_config['model']
            or retrieval['embedding_provider'] != embedding_config['provider']):
        raise ValueError('Release embedding configuration does not match the supported encoder')
    if (model['provider'] != 'openrouter' or model['reasoning'] != 'none'
            or not data['root_url'].startswith('https://') or not data['root_url'].endswith('/')
            or not 0 < model['decisions_timeout_seconds'] <= 45
            or not 1 < conversation['turn_timeout_seconds'] <= 45
            or not 1 <= conversation['model_max_attempts'] <= 2
            or retrieval['internal_candidates'] not in (3, 5, 10, 20, 55)
):
        raise ValueError('Unsupported release configuration')
    settings = {name: setting.default for name, setting in registry.SETTINGS.items()
                if setting.cls != 'secret'}
    settings.update({
        'DEMO_VERSION': data['release_version'],
        'ROOT_URL': data['root_url'], 'LLM_PROVIDER': model['provider'],
        'OPENROUTER_MODEL': model['generation'], 'OPENROUTER_PROVIDER': model['generation_provider'],
        'FAQ_MATCH_MODEL': model['generation'],
        'OPENROUTER_REASONING_EFFORT': model['reasoning'],
        'OPENROUTER_DECISIONS_MODEL': model['decisions'],
        'OPENROUTER_DECISIONS_PROVIDER': model['decisions_provider'],
        'DECISIONS_TIMEOUT_SECONDS': model['decisions_timeout_seconds'],
        'CONVERSATION_TURN_TIMEOUT_SECONDS': conversation['turn_timeout_seconds'],
        'CONVERSATION_MODEL_MAX_ATTEMPTS': conversation['model_max_attempts'],
        'FAQ_INTERNAL_CANDIDATES': retrieval['internal_candidates'],
        'INTERACTION_LOG': '1' if data['ops']['interaction_log'] else '0',
    })
    if validate_secrets:
        retired = RETIRED_ENV | {name for name, setting in registry.SETTINGS.items()
                                 if setting.cls in registry.VERSIONED and setting.env}
        if 'OPENAI_API_KEY' in os.environ:
            log.warning('OPENAI_API_KEY is unused by the supported release; remove it from the environment')
        present = sorted(name for name in retired if name in os.environ)
        required = REQUIRED_ENV if role == 'app' else RETRIEVAL_ENV
        missing = [name for name in required if not os.environ.get(name, '').strip()]
        problems = []
        if present:
            problems.append('Remove retired environment settings: ' + ', '.join(present))
        if missing:
            problems.append('Set required environment values: ' + ', '.join(missing))
        if problems:
            raise ValueError('; '.join(problems))
    registry.install_release(settings)
    return _freeze({**data, 'embeddings': {'model': retrieval['embedding_model'],
                                          'provider': retrieval['embedding_provider']},
                    'settings': settings})
