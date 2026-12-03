"""Registry of every behavioural setting, with one version id for the whole configuration.

What it holds: the settings table (name, type, default, class, description) and the readers for it.
What it does not hold: model instruction text (prompts/ does, read through dcrai.prompts) or secrets (never read here).

    registry.get(name)        release value when active; otherwise environment first, then the default
    registry.flag(name)       get() for a flag, as a bool
    registry.snapshot()       {'version', 'prompts_version', 'schema', 'prompts', 'settings', 'data'}
    registry.version()        12 hex characters over prompt digests, versioned settings and the two FAQ data digests
    registry.write_snapshot() traces/registry/<version>.json with the full prompt texts, once per version
    registry.describe()       the table as a list of dicts, for docs and checks

Classes. threshold, flag, model, retrieval and constant change behaviour and enter the version. ops and secret do not.
A secret is never read, listed with a value, snapshotted or logged here: get() refuses it.
A value that does not parse as its type gives the default and one warning. A flag is true only for the string 1.
Settings with env=False (the three constants) have no environment variable and always return the default.
"""
import hashlib
import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from dcrai import paths, prompts

log = logging.getLogger(__name__)

VERSIONED = frozenset({'threshold', 'flag', 'model', 'retrieval', 'constant'})
SCHEMA = 1
DATA_FILES = {'faq_records': 'faq_qa_records.json', 'faq_embeddings_meta': 'faq_embeddings_meta.json'}


@dataclass(frozen=True)
class Setting:
    name: str
    type: str          # flag | float | int | str | path
    default: object
    cls: str           # threshold | flag | model | retrieval | constant | ops | secret
    description: str
    env: bool = True   # False: no environment variable, the default is the value


def _s(name, type_, default, cls, description, env=True):
    return Setting(name, type_, default, cls, description, env)


SETTINGS = {s.name: s for s in [
    _s('DEMO_VERSION', 'str', '1.0.0', 'constant', 'Supported demo semantic version.', env=False),
    _s('LLM_PROVIDER', 'str', 'openrouter', 'model', 'Structured generation and Decisions use OpenRouter.'),
    _s('OPENROUTER_REASONING_EFFORT', 'str', 'none', 'model', 'Generation reasoning policy: none or low.'),
    _s('OPENROUTER_MODEL', 'str', 'openai/gpt-6-luna', 'model', 'Default OpenRouter generation model slug.'),
    _s('OPENROUTER_PROVIDER', 'str', 'openai', 'model', 'Required OpenRouter endpoint slug; fallbacks disabled.'),
    _s('OPENROUTER_DECISIONS_PROVIDER', 'str', 'openai', 'model', 'Optional provider restriction for OpenRouter Decisions.'),
    _s('OPENROUTER_DECISIONS_MODEL', 'str', 'openai/gpt-6-luna-decisions', 'model', 'OpenRouter Decisions model slug.'),
    _s('DECISIONS_TIMEOUT_SECONDS', 'float', 20.0, 'model', 'Timeout of one Decisions request, in seconds.'),
    _s('DECISIONS_FOLLOWUP_MIN', 'float', 0.7, 'threshold', 'Probability that a modelled follow-up belongs to the answered FAQ.'),
    _s('FAQ_MATCH_MODEL', 'str', 'openai/gpt-6-luna', 'model', 'Structured generation model, shared with the release route.'),
    _s('FAQ_SINGLE_THRESHOLD', 'float', 0.80, 'threshold', 'Score at or above which one FAQ is a single match.'),
    _s('FAQ_MIN_THRESHOLD', 'float', 0.50, 'threshold', 'Score below which a FAQ is not a candidate.'),
    _s('FAQ_MARGIN_THRESHOLD', 'float', 0.12, 'threshold', 'Score gap to the runner-up needed for a single match.'),
    _s('FAQ_MAX_CANDIDATES', 'int', 3, 'threshold', 'Largest number of candidates returned (1 to 3).'),
    _s('FAQ_MATCH_TIMEOUT_SECONDS', 'float', 15.0, 'model', 'Timeout of one Responses call, in seconds.'),
    _s('FAQ_QUERY_PROMPT', 'str', '', 'retrieval', 'Prompt applied to the user query only when embedding it; empty means none.'),
    _s('CONVERSATION_TURN_TIMEOUT_SECONDS', 'float', 45.0, 'model', 'Total V3 reliability turn budget, including lock waits and retries.'),
    _s('CONVERSATION_MODEL_MAX_ATTEMPTS', 'int', 2, 'model', 'Maximum attempts in a reliability model stage, including fallback.'),
    _s('FAQ_INTERNAL_CANDIDATES', 'int', 20, 'retrieval', 'V3 internal candidate count: 3, 5, 10, 20, or diagnostic 55.'),
    _s('PROMPT_TTL', 'int', 1800, 'constant', 'Seconds a chat prompt stays answerable.', env=False),
    _s('INTERACTION_LOG', 'str', '1', 'ops', 'Set to 0 to stop writing interaction logs and registry snapshots.'),
    _s('INTERACTION_LOG_DIR', 'path', 'traces/interactions', 'ops', 'Folder of the per-interaction JSONL files.'),
    _s('RUNTIME_TRACE_DIR', 'path', 'traces/runtime', 'ops', 'Folder of simulation snapshots and choice diagnostics.'),
    _s('FAQ_API_PORT', 'int', 8090, 'ops', 'Port of the FAQ search API.'),
    _s('FAQ_API_KEY', 'str', '', 'secret', 'Key of the FAQ search API.'),
    _s('OPENROUTER_API_KEY', 'str', None, 'secret', 'OpenRouter key.'),
    _s('DCR_RUNTIME_CONFIG_JSON', 'str', None, 'secret', 'Private per-service runtime parameter injected by the deployment launcher.'),
    _s('DEMO_USERNAME', 'str', None, 'secret', 'Shared demo username.'),
    _s('DEMO_PASSWORD_HASH', 'str', None, 'secret', 'Private shared demo password hash.'),
    _s('API_KEY', 'str', None, 'secret', 'DCR API key.'),
    _s('TOKEN', 'str', None, 'secret', 'DCR bearer token.'),
    _s('ROOT_URL', 'str', None, 'ops', 'Base URL of the DCR REST API.'),
    _s('DCR_GRAPH_ID', 'str', '', 'ops', 'Allowed deployment graph ID.'),
    _s('KNOWLEDGE_BUNDLE_DIR', 'path', '', 'ops', 'Directory containing the validated knowledge bundle.'),
    _s('APP_RELEASE_COMMIT', 'str', 'local', 'ops', 'Full source commit SHA injected by the release controller.'),
]}


def _parse(setting, raw):
    kind = setting.type
    if kind == 'flag':
        return raw == '1'
    if kind == 'float':
        return float(raw)
    if kind == 'int':
        return int(raw)
    return raw


_release_settings = None


def install_release(settings):
    """Install a private immutable copy of the validated release settings."""
    global _release_settings
    _release_settings = MappingProxyType(dict(settings))


def get(name):
    """Typed release value, or environment first then default before activation."""
    try:
        setting = SETTINGS[name]
    except KeyError:
        raise KeyError(f'Unknown setting {name!r}; add it to dcrai/registry.py') from None
    if setting.cls == 'secret':
        raise KeyError(f'{name} is a secret and is never read through the registry')
    if _release_settings is not None:
        return _release_settings[name]
    if not setting.env:
        return setting.default
    raw = os.environ.get(name)
    if raw is None:
        return setting.default
    try:
        return _parse(setting, raw)
    except ValueError:
        log.warning('Setting %s has an unparsable value; using the default %r', name, setting.default)
        return setting.default


def flag(name):
    """A flag as a bool: true only for the string 1."""
    value = get(name)
    if SETTINGS[name].type != 'flag':
        raise TypeError(f'{name} is not a flag')
    return value


def describe():
    """The table as dicts. Secrets carry no value."""
    rows = []
    for s in SETTINGS.values():
        row = dict(name=s.name, type=s.type, default=s.default, cls=s.cls, description=s.description, env=s.env)
        if s.cls != 'secret':
            row['value'] = get(s.name)
        else:
            row['default'] = None
        rows.append(row)
    return rows


_digests = {}


def _file_digest(path):
    """12 hex characters over the file bytes, cached by (mtime_ns, size). 'missing' when the file is absent."""
    path = Path(path)
    try:
        stat = path.stat()
    except OSError:
        return 'missing'
    key = (stat.st_mtime_ns, stat.st_size)
    cached = _digests.get(str(path))
    if cached and cached[0] == key:
        return cached[1]
    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    _digests[str(path)] = (key, digest)
    return digest


def snapshot():
    """Everything that decides behaviour, with its version. Secrets and ops settings are left out."""
    values = {n: get(n) for n, s in SETTINGS.items() if s.cls in VERSIONED}
    data = {key: _file_digest(paths.FAQ_DATA / filename) for key, filename in DATA_FILES.items()}
    body = {'schema': SCHEMA, 'prompts': prompts.registry(), 'settings': values, 'data': data}
    version = hashlib.sha256(json.dumps(body, sort_keys=True).encode('utf-8')).hexdigest()[:12]
    return dict(version=version, prompts_version=prompts.version(), **body)


def version():
    return snapshot()['version']


def write_snapshot(directory=None):
    """Write <version>.json with the full prompt texts, once. Returns the path. Does nothing when it exists."""
    directory = Path(directory if directory is not None else paths.REGISTRY_SNAPSHOTS)
    snap = snapshot()
    target = directory / f"{snap['version']}.json"
    if target.exists():
        return target
    snap['prompt_texts'] = {name: prompts.get(name) for name in snap['prompts']}
    directory.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + '.tmp')
    temporary.write_text(json.dumps(snap, ensure_ascii=False, indent=1, sort_keys=True), encoding='utf-8')
    os.replace(temporary, target)
    return target
