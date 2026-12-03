"""Request-thread publication and conservative, read-only DCR recovery."""
import copy
import hashlib
import json
import math
import re
import threading

from dcrai import registry
from dcrai.observability import turn_trace


class SessionPaused(RuntimeError):
    pass


def timeout_seconds():
    value = registry.get('CONVERSATION_TURN_TIMEOUT_SECONDS')
    return value if math.isfinite(value) and 1 < value <= 45 else 45.0


def metadata():
    return {'reliability': True, 'turn_timeout_seconds': timeout_seconds()}


def _draft(state):
    # Locks remain process-local synchronization objects. Everything that can be
    # changed during a turn is isolated until the request thread accepts it.
    return {key: value if key.endswith('_lock') else copy.deepcopy(value)
            for key, value in state.items()}


def _failure(state, surface, code, stage, paused=False):
    danish = state.get('conversation_language') == 'da'
    if paused:
        message = ('Sessionen er sat på pause, mens vi kontrollerer dens status. Dine oplysninger vises stadig.'
                   if danish else 'This session is paused while its status is checked. Your progress is still shown.')
    elif code == 'timeout':
        message = ('Det tog for lang tid at behandle spørgsmålet. Prøv igen.' if danish else
                   'This question took too long to process. Please try again.')
    else:
        message = ('Tjenesten er midlertidigt utilgængelig. Prøv igen.' if danish else
                   'The service is temporarily unavailable. Please try again.')
    result = dict(status='recovery_required' if paused else code, response=message,
                  failure={'code': code, 'stage': stage}, recovery_required=paused,
                  retryable=not paused, **metadata())
    if surface == 'panel':
        result.update(application=True, field=(state.get('application_prompt') or {}).get('field'))
    else:
        result.update(faq=True, retrieval=True)
    return result


def paused_response(state, surface):
    pause = state.get('_reliability_pause')
    return _failure(state, surface, 'state_uncertain', 'recovery', True) if pause else None


def valid_request_id(value):
    return isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', value) is not None


def invalid_request_id(state, surface):
    result = _failure(state, surface, 'request_id_required', 'request')
    result['response'] = 'Please reload this page before sending another question.'
    result['retryable'] = False
    return result


def _pause(state, work, turn, reason):
    # Never publish a partially completed local turn or replay an uncertain POST.
    state['_reliability_pause'] = dict(reason=reason, pending=copy.deepcopy(turn.pending_dcr_write))
    if work.get('_reliability_pending_dcr'):
        state['_reliability_pending_dcr'] = copy.deepcopy(work['_reliability_pending_dcr'])


def run(state, data, function, surface='chat', lock=None, request_id=None):
    """One deadline includes lock waiting, networking, and final publication."""
    from dcrai import reliability as rl
    lock = lock or state.setdefault('application_lock' if surface == 'panel' else 'faq_lock', threading.RLock())
    if registry.get('LLM_PROVIDER') != 'openrouter':
        result = _failure(state, surface, 'configuration', 'provider')
        result['retryable'] = False
        return result
    with rl.TurnDeadline(state=state, timeout=timeout_seconds(), reserve=1) as turn:
        acquired = lock.acquire(timeout=max(0, rl.remaining()))
        if not acquired:
            return _failure(state, surface, 'timeout', 'session_lock')
        request_hash = None
        completed = False

        def finish(result):
            nonlocal completed
            completed = True
            state['_reliability_last_failure'] = copy.deepcopy(result.get('failure'))
            if request_id and request_hash:
                cache = state.setdefault('_reliability_requests', {})
                cache[request_id] = {'hash': request_hash, 'result': copy.deepcopy(result)}
                while len(cache) > 32:
                    cache.pop(next(iter(cache)))
            return result

        try:
            rl.ensure_active('session_lock')
            if request_id:
                request_hash = hashlib.sha256(json.dumps(
                    [function.__name__, data], sort_keys=True, separators=(',', ':')).encode()).hexdigest()
                previous = state.get('_reliability_requests', {}).get(request_id)
                if previous:
                    if previous['hash'] != request_hash:
                        result = _failure(state, surface, 'request_id_conflict', 'request')
                        result['retryable'] = False
                        return result
                    if previous.get('result') is not None:
                        result = copy.deepcopy(previous['result'])
                        result['duplicate_request'] = True
                        return result
                    state['_reliability_pause'] = dict(reason='request_incomplete', pending={'unknown': True})
                    return finish(_failure(state, surface, 'state_uncertain', 'request', True))
                state.setdefault('_reliability_requests', {})[request_id] = {'hash': request_hash, 'result': None}
            paused = paused_response(state, surface)
            if paused:
                return finish(paused)
            work = _draft(state)

            def invoke(working, payload):
                try:
                    result = function(working, payload)
                    rl.ensure_active('publication')
                    if turn.pending_dcr_write:
                        raise rl.RecoveryRequired('DCR execution could not be confirmed')
                    if turn.dcr_writes_confirmed:
                        from dcrai.dcr import dcr_repository as repo
                        working['simulation_state'] = repo.get_raw_events(working)
                        rl.ensure_active('publication')
                        working['_reliability_accepted_marking'] = _faq_marking(working['simulation_state'])
                    if result.get('status') in ('unavailable', 'faq_unavailable') and getattr(turn, 'last_model_failure', None):
                        result['failure'] = dict(turn.last_model_failure)
                        result.update(recovery_required=False, retryable=True)
                    return result
                except (rl.DeadlineExceeded, rl.RecoveryRequired, rl.TransportError) as error:
                    stage = getattr(error, 'stage', None) or turn.failure_stage or 'operation'
                    code = 'timeout' if isinstance(error, rl.DeadlineExceeded) else 'unavailable'
                    pause = bool(turn.pending_dcr_write or turn.dcr_writes_confirmed)
                    if pause:
                        _pause(state, working, turn, code)
                    turn_trace.note(reliability_failure={'code': code, 'stage': stage,
                                                         'recovery_required': pause})
                    return _failure(state, surface, code, stage, pause)

            invoke.__name__ = function.__name__
            result = turn_trace.turn(surface)(invoke)(work, data)
            # An unsuccessful turn may be logged, but must not replace usable
            # conversational context with its proposed rewrite or topic.
            failed = result.get('failure') or result.get('status') in ('unavailable', 'faq_unavailable')
            if not result.get('failure') or not result.get('recovery_required') and not turn.cancelled:
                rl.ensure_active('publication')
                if failed:
                    for key in ('conversation_v3', 'conversation_language'):
                        if key in state:
                            work[key] = state[key]
                        else:
                            work.pop(key, None)
                work['_reliability_view'] = copy.deepcopy(result)
                state.clear()
                state.update(work)
            state['turn'] = max(state.get('turn', 0), work.get('turn', 0))
            state['_reliability_last_failure'] = result.get('failure')
            result.update(metadata())
            return finish(result)
        except rl.DeadlineExceeded as error:
            pause = bool(turn.pending_dcr_write or turn.dcr_writes_confirmed)
            if pause:
                _pause(state, locals().get('work', state), turn, 'timeout')
            return finish(_failure(state, surface, 'timeout', getattr(error, 'stage', 'operation'), pause))
        except Exception:
            if turn.pending_dcr_write or turn.dcr_writes_confirmed:
                _pause(state, locals().get('work', state), turn, 'interrupted')
                return finish(_failure(state, surface, 'unavailable', turn.failure_stage or 'operation', True))
            raise
        finally:
            if request_id and request_hash and not completed:
                cache = state.get('_reliability_requests', {})
                if cache.get(request_id, {}).get('result') is None:
                    finish(_failure(state, surface, 'unavailable', 'request', bool(state.get('_reliability_pause'))))
            lock.release()


def _write_proven(pending, payload):
    if not pending:
        return True
    event = next((event for event in payload.get('events', [])
                  if event.get('id') == pending.get('event_id')), None)
    if not event or not event.get('executed'):
        return False
    expected = pending.get('expected_value')
    value = lambda item: '' if item is None else str(item)
    if value(event.get('value')) != value(expected):
        return False
    before = pending.get('before')
    if not isinstance(before, dict) or 'executed' not in before or 'value' not in before:
        return False
    if not (type(before['executed']) is bool or isinstance(before['executed'], str) and before['executed'].strip()):
        return False
    # Repeated identical values or an unchanged executed flag are not evidence
    # that this particular outstanding POST completed.
    return (before['executed'] is False or before['executed'] != event.get('executed')
            or value(before['value']) != value(event.get('value')))


def _faq_marking(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get('events'), list):
        return None
    from dcrai.application import application_runtime as ar
    fields = ('id', 'enabled', 'included', 'pending', 'executed', 'value', 'choiceValues')
    events = sorted(({key: event.get(key) for key in fields} for event in payload['events']
                     if not ar.is_application_event(event) and not ar.is_application_terminal(event)),
                    key=lambda event: str(event.get('id')))
    return hashlib.sha256(json.dumps(events, sort_keys=True, default=str).encode()).hexdigest()


def recover(state, surface='chat'):
    """Only GET authoritative state. Never run a Robot/event or recreate a session."""
    from dcrai import reliability as rl
    from dcrai.chat import retrieval_runtime as rr
    from dcrai.dcr import dcr_repository as repo
    lock = state.setdefault('application_lock' if surface == 'panel' else 'faq_lock', threading.RLock())
    with rl.TurnDeadline(state=state, timeout=timeout_seconds(), reserve=1):
        if not lock.acquire(timeout=max(0, rl.remaining())):
            return _failure(state, surface, 'timeout', 'session_lock', True)
        try:
            pause = state.get('_reliability_pause')
            payload = repo.get_raw_events(state)
            rl.ensure_active('recovery')
            if not pause:
                expected = state.get('_reliability_accepted_marking') or _faq_marking(state.get('simulation_state'))
                if expected is None or _faq_marking(payload) != expected:
                    state['_reliability_pause'] = dict(reason='conversation_state_changed', pending=None)
                    result = _failure(state, surface, 'state_uncertain', 'recovery', True)
                    result['restart_available'] = True
                    return result
                session_view = _session_view(state, payload)
                if surface == 'panel' and session_view is None:
                    state['_reliability_pause'] = dict(reason='application_state_changed', pending=None)
                    result = _failure(state, surface, 'state_uncertain', 'recovery', True)
                    result['restart_available'] = True
                    return result
                return dict(status='recovered', response='The session is ready.', recovery_required=False,
                            retryable=True, last_response=copy.deepcopy(state.get('_reliability_view')),
                            session_view=session_view, **metadata())
            pending = pause.get('pending') or state.get('_reliability_pending_dcr')
            triage = rr.event(payload, rr.TRIAGE)
            proof = _write_proven(pending, payload)
            ready = bool(triage and triage.get('enabled') is True)
            if surface == 'panel':
                from dcrai.application import application_runtime as ar
                before = (state.get('application_prompt') or {}).get('marking')
                ready = ready and before is not None and ar.application_marking(payload) == before
            if not proof or not ready:
                result = _failure(state, surface, 'state_uncertain', 'recovery', True)
                result['restart_available'] = True
                return result
            # The caller thread publishes only a verified, fresh DCR snapshot.
            state['simulation_state'] = payload
            state['_reliability_accepted_marking'] = _faq_marking(payload)
            for key in ('_reliability_pause', '_reliability_pending_dcr', 'retrieval_prompt', 'application_match'):
                state.pop(key, None)
            return dict(status='recovered', response='Session checked. Please ask your question again.',
                        recovery_required=False, retryable=True, session_view=_session_view(state, payload), **metadata())
        except (rl.DeadlineExceeded, rl.TransportError):
            return _failure(state, surface, 'state_uncertain', 'recovery', True)
        finally:
            lock.release()


def _session_view(state, payload):
    if 'application_answers' not in state:
        return None
    from dcrai.application import application_runtime as ar
    prompt = state.get('application_prompt') or {}
    if not prompt.get('field') or ar.application_marking(payload) != prompt.get('marking'):
        return None
    return dict(application=True, status='question', field=prompt['field'], prompt_id=prompt['ticket'],
                answers=copy.deepcopy(state.get('application_answers', [])), form=ar.form_shape(payload))
