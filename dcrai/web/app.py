"""HTTP boundary for the supported retrieval and application simulations."""
import hashlib
import json
import os
import re
import threading
import time
import xml.etree.ElementTree as ET

from flask import Flask, g, jsonify, redirect, request, send_from_directory
from werkzeug.exceptions import HTTPException

from dcrai import paths, registry
from dcrai.application import application_runtime
from dcrai.chat import reliability_runtime, retrieval_runtime
from dcrai.dcr.choices import StateError
from dcrai.dcr import dcr_repository as repo
from dcrai.observability import interaction_log as ilog, runtime_version

SESSION_PATTERN = re.compile(r'[A-Za-z0-9_.:-]{1,128}\Z')
SESSION_TTL = 1800
MAX_SESSIONS = 128


def create_app(settings, enforce_release=False):
    graph_id = str(settings['graph_id'])
    if not graph_id.isdigit():
        raise ValueError('DCR_GRAPH_ID must be numeric')
    credentials = {key: settings[key] for key in ('api_key', 'token', 'root_url')}
    app = Flask(__name__, static_folder=str(paths.ROOT / 'static'))
    if enforce_release:
        from dcrai.web.access import DemoAccess
        app.wsgi_app = DemoAccess(app.wsgi_app, os.environ.get('DEMO_USERNAME'),
                                 os.environ.get('DEMO_PASSWORD_HASH'))
    app.config['MAX_CONTENT_LENGTH'] = 65536
    sessions = {}
    active = {}
    touched = {}
    guard = threading.Lock()
    if enforce_release:
        ilog.ENABLED = registry.get('INTERACTION_LOG') != '0'
    loaded = runtime_version.loaded_snapshot()
    app.extensions['pilot_sessions'] = sessions

    @app.before_request
    def validate_request():
        g.request_started = time.monotonic()
        if request.method != 'POST':
            if request.path == '/api/conversation/status':
                sid = request.headers.get('X-Session-ID', '')
                if not SESSION_PATTERN.fullmatch(sid):
                    return jsonify(error='Invalid session ID.'), 400
            else:
                return None
        else:
            sid = request.headers.get('X-Session-ID', '')
            if not SESSION_PATTERN.fullmatch(sid):
                return jsonify(error='Invalid session ID.'), 400
            data = request.get_json(silent=True)
            if not isinstance(data, dict):
                return jsonify(error='A JSON object is required.'), 400
            if any(isinstance(v, str) and len(v) > 12000 for v in data.values()):
                return jsonify(error='Input is too long.'), 400
            if request.path in ('/init', '/application/init') and str(data.get('graph_id', '')) != graph_id:
                return jsonify(error='Graph is not available.'), 403
        now = time.monotonic()
        with guard:
            for old in list(touched):
                if not active.get(old) and now - touched[old] >= SESSION_TTL:
                    sessions.pop(old, None)
                    touched.pop(old, None)
                    active.pop(old, None)
            initializing = request.path in ('/init', '/application/init')
            if initializing and active.get(sid):
                return jsonify(error='Session is busy.'), 409
            if initializing and sid not in touched:
                if len(touched) >= MAX_SESSIONS:
                    return jsonify(error='Session capacity reached. Please try again later.'), 503
                touched[sid] = now
            if sid in touched:
                active[sid] = active.get(sid, 0) + 1
                touched[sid] = now
                g.pilot_sid = sid
        return None

    @app.after_request
    def record_request(response):
        route = request.url_rule.rule if request.url_rule else 'unmatched'
        event = {'route': route, 'http_status': response.status_code,
                 'duration_ms': round((time.monotonic() - g.request_started) * 1000, 1),
                 'release': loaded['loaded_registry_version']}
        app.logger.info('request_complete %s', json.dumps(event, sort_keys=True))
        if request.path.startswith('/api/') or request.method != 'GET':
            response.headers['Cache-Control'] = 'no-store'
        return response

    @app.teardown_request
    def release_session(_error):
        sid = getattr(g, 'pilot_sid', None)
        if sid:
            with guard:
                active[sid] -= 1
                touched[sid] = time.monotonic()

    @app.errorhandler(HTTPException)
    def http_error(error):
        return jsonify(error=error.name), error.code

    @app.errorhandler(Exception)
    def error(_error):
        app.logger.error('Request failed type=%s', type(_error).__name__)
        return jsonify(error='The service is temporarily unavailable.'), 500

    @app.get('/')
    def index():
        query = '?' + request.query_string.decode('utf-8') if request.query_string else ''
        return redirect('/demo' + query)

    @app.get('/demo')
    @app.get('/mitid')
    @app.get('/application')
    def demo():
        return send_from_directory(os.path.join(app.static_folder, 'demo'), 'index.html')

    @app.get('/api/config')
    def config():
        return jsonify(graph_id=graph_id, default_graph_id=graph_id, release_id=registry.version(),
                       release_version=registry.get('DEMO_VERSION'),
                       capabilities={'faq': True, 'application': True, 'reliability': True})

    @app.get('/health/live')
    def live():
        return jsonify(status='live', **settings.get('health_identity', {'release_version': registry.get('DEMO_VERSION')}))

    @app.get('/health/ready')
    def ready():
        try:
            from faq_search.knowledge_release import validate
            bundle = os.environ.get('KNOWLEDGE_BUNDLE_DIR')
            if not bundle:
                raise ValueError('Bundle is not configured')
            validate(bundle)
        except Exception:
            return jsonify(status='not_ready'), 503
        return jsonify(status='ready')

    @app.post('/init')
    def init():
        sid = request.headers['X-Session-ID']
        state = dict(credentials, graph_id=graph_id, user='demo')
        sessions[sid] = state
        try:
            graph = repo.get_graph(state)
            if graph is None:
                return jsonify(error='Graph not found.'), 404
            state['graph_xml'] = ET.tostring(graph, encoding='unicode')
            language = graph.findtext('./specification/resources/custom/graphLanguage', default='en').lower()
            language = 'da' if language.startswith('da') else 'es' if language.startswith('es') else 'en'
            state['graph_language'] = language
            simulation_id = repo.create_simulation(state)
            if not simulation_id:
                return jsonify(error='Could not create simulation.'), 502
            state['simulation_id'] = simulation_id
            events = repo.get_events(state)
            state['simulation_state'] = events
            if not retrieval_runtime.is_retrieval(events):
                return jsonify(error='The configured graph does not support FAQ retrieval.'), 400
            ilog.start(state, graph_id, simulation_id, interface='chat')
            response = retrieval_runtime.initialize(state, events)
            response.update(welcome=graph.get('title'), simulation_id=simulation_id, graph_language=language)
            response.update(reliability_runtime.metadata())
            return jsonify(response)
        except Exception as error:
            app.logger.error('FAQ initialization failed type=%s', type(error).__name__)
            return jsonify(error='DCR is temporarily unavailable.'), 502

    @app.post('/chat')
    def chat():
        state = sessions.get(request.headers['X-Session-ID'])
        if not state or not state.get('simulation_id') or not state.get('retrieval_mode'):
            return jsonify(error='Start a FAQ session first.'), 400
        request_id = request.headers.get('X-Conversation-Request-ID')
        if not reliability_runtime.valid_request_id(request_id):
            return jsonify(reliability_runtime.invalid_request_id(state, 'chat')), 400
        try:
            return jsonify(reliability_runtime.run(state, request.get_json(), retrieval_runtime.handle, request_id=request_id))
        except StateError:
            return jsonify(faq=True, status='graph_state_error', error='DCR state is unavailable.'), 409
        except Exception:
            return jsonify(faq=True, status='unavailable', response='The FAQ service is temporarily unavailable.'), 502

    @app.post('/api/conversation/recover')
    def recover():
        state = sessions.get(request.headers['X-Session-ID'])
        if not state or not state.get('simulation_id'):
            return jsonify(error='Start a session first.'), 400
        panel = 'application_answers' in state
        try:
            result = reliability_runtime.recover(state, 'panel' if panel else 'chat')
            result.update(application=True) if panel else result.update(faq=True, retrieval=True)
            return jsonify(result)
        except Exception:
            return jsonify(error='Session status could not be checked.', recovery_required=True, reliability=True), 502

    @app.errorhandler(reliability_runtime.SessionPaused)
    def paused(_error):
        state = sessions.get(request.headers.get('X-Session-ID')) or {}
        return jsonify(reliability_runtime.paused_response(state, 'panel')), 409

    @app.get('/api/conversation/status')
    def status():
        state = sessions.get(request.headers['X-Session-ID']) or {}
        graph = ET.fromstring(state.get('graph_xml') or '<dcrgraph/>')
        triage = graph.find('.//specification/resources/events//event[@id="FAQ_Triage"]')
        effects = []
        for item in graph.findall('.//specification/resources/events//event'):
            custom = item.find('custom')
            if custom is not None and custom.findtext('eventType'):
                effects.append(dict(event_id=item.get('id'), effect=custom.findtext('eventType'),
                                    parameter_names=[p.get('title') for p in custom.findall('eventTypeData/parameter')]))
        names = ('DEMO_VERSION', 'CONVERSATION_TURN_TIMEOUT_SECONDS', 'CONVERSATION_MODEL_MAX_ATTEMPTS',
                 'FAQ_INTERNAL_CANDIDATES', 'FAQ_MATCH_MODEL', 
                 'FAQ_MATCH_TIMEOUT_SECONDS', 'DECISIONS_TIMEOUT_SECONDS')
        values = {name: registry.get(name) for name in names}
        values.update({name: registry.get(name) for name, setting in registry.SETTINGS.items()
                       if (name == 'LLM_PROVIDER' or name.startswith('OPENROUTER_')) and setting.cls != 'secret'})
        result = dict(registry_version=registry.version(), prompts_version=registry.snapshot()['prompts_version'],
                      settings=values, graph_id=state.get('graph_id'), simulation_id=state.get('simulation_id'),
                      interaction_id=(state.get('interaction') or {}).get('id'),
                      graph_revision=ilog.graph_revision(state.get('graph_id'), state.get('graph_xml')),
                      triage_description=triage.findtext('./custom/eventDescription') if triage is not None else None,
                      effects=effects, reasoning_policy='explicit_per_role_with_metadata_preflight',
                      last_search={k: v for k, v in (state.get('last_search') or {}).items()
                                   if k in ('turn', 'decision', 'retrieved', 'contract_version', 'catalogue_version', 'index_version')},
                      interpretation=dict(state.get('conversation_interpretation') or {}),
                      recovery_required=bool(state.get('_reliability_pause')), last_failure=state.get('_reliability_last_failure'))
        result.update(loaded)
        result['runtime_source_matches_disk'] = runtime_version.source_digest() == loaded['runtime_source_sha256']
        if 'application_answers' in state:
            try:
                marking = application_runtime.application_marking(application_runtime.fetch(state))
            except Exception:
                return jsonify(error='DCR state evidence is temporarily unavailable.'), 502
            result['application_marking_version'] = hashlib.sha256(json.dumps(marking, sort_keys=True).encode()).hexdigest()[:16]
            result['field_id'] = ((state.get('application_prompt') or {}).get('field') or {}).get('id')
        response = jsonify(result)
        response.headers['Cache-Control'] = 'no-store'
        return response

    application_runtime.install(app, sessions, lambda: dict(credentials))
    return app
