"""Capture fictional conversation sequences against a running app; never load .env.

Each case has setup accepted by phase2_live and steps containing exactly one of
message or select. A select must match an option actually displayed by the
immediately preceding response. No semantic grading is performed.
"""
import argparse
from datetime import datetime, timezone
import json
import ipaddress
import os
from pathlib import Path
import time
import uuid
from urllib.parse import urlsplit

import requests

from evals.support.phase2_live import _establish_field, _establish_turn, _read_response, save_progress, validate_setup
from evals.support.phase2_observations import load_cases
from evals.support.phase2_provenance import collect_local


class BoundedSession:
    def __init__(self, session, timeout):
        self.session, self.timeout = session, timeout
        self.headers = session.headers
        username, password = os.environ.get('DCR_EVAL_USERNAME'), os.environ.get('DCR_EVAL_PASSWORD')
        if bool(username) != bool(password):
            raise ValueError('Set both DCR_EVAL_USERNAME and DCR_EVAL_PASSWORD for shared demo access')
        if username:
            self.session.auth = (username, password)
        self.private_auth = bool(username)

    def _check_target(self, url):
        if not self.private_auth:
            return
        parsed = urlsplit(url)
        try:
            loopback = ipaddress.ip_address(parsed.hostname or '').is_loopback
        except ValueError:
            loopback = parsed.hostname == 'localhost'
        if parsed.scheme != 'https' and not (parsed.scheme == 'http' and loopback):
            raise ValueError('Shared demo credentials require HTTPS or a local loopback address')

    def post(self, url, json, timeout):
        self._check_target(url)
        return self.session.post(url, json=json, timeout=min(timeout, self.timeout),
                                 headers={'X-Conversation-Request-ID': uuid.uuid4().hex})

    def get(self, url, timeout):
        self._check_target(url)
        return self.session.get(url, timeout=min(timeout, self.timeout))


def visible(data):
    """Capture user-visible evidence, excluding session and opaque prompt tokens."""
    keys = ('status', 'response', 'answer', 'faq_response', 'faq_id', 'answered', 'field', 'handover', 'searched_for',
            'failure', 'recovery_required', 'retryable', 'duplicate_request', 'reliability', 'turn_timeout_seconds')
    result = {key: data[key] for key in keys if key in data}
    prompt = data.get('prompt')
    if isinstance(prompt, dict):
        result['prompt'] = {k: prompt[k] for k in ('kind', 'text', 'options') if k in prompt}
    if isinstance(data.get('candidates'), list):
        result['candidates'] = data['candidates']
    return result


def select_request(surface, data, value):
    if surface == 'application_help':
        options = data.get('candidates') or []
        offered = [c.get('candidate_key') for c in options if isinstance(c, dict)]
        if value not in offered or not data.get('match_id'):
            raise ValueError('requested choice was not displayed')
        return '/application/confirm', {'match_id': data['match_id'], 'candidate_key': value}
    prompt = data.get('prompt') or {}
    options = prompt.get('options') or []
    offered = [c.get('value') for c in options if isinstance(c, dict)]
    if value not in offered or not prompt.get('id'):
        raise ValueError('requested choice was not displayed')
    return '/chat', {'action': 'reply', 'retrieval_prompt_id': prompt['id'], 'value': value}


def run_sequence(case, graph, base, session_factory, timeout=30, snapshot=None):
    """Return observed responses; optional snapshot(session, base) reads synthetic form state.

    Snapshot callers must return only fictional data and should document their source.
    It is deliberately not wired to an unverified application endpoint.
    """
    if not 0 < timeout <= 120:
        raise ValueError('timeout must be between 0 and 120 seconds')
    setup = validate_setup(case)
    steps = case.get('steps', [{'message': case['message']}])
    if not isinstance(steps, list) or not steps:
        raise ValueError('steps must be a nonempty list')
    for step in steps:
        if not isinstance(step, dict) or set(step) not in ({'message'}, {'select'}, {'select_label'}, {'require_status'}):
            raise ValueError('each step must contain only message, select, select_label or require_status')
        if not isinstance(next(iter(step.values())), str) or not next(iter(step.values())).strip():
            raise ValueError('step value must be nonempty text')
    surface = case['surface']
    session = BoundedSession(session_factory(), timeout)
    session.headers['X-Session-ID'] = 'poc-' + uuid.uuid4().hex
    result = {'case_id': case['id'], 'surface': surface, 'setup_status': 'inconclusive',
              'sequence_status': 'not_started', 'steps': []}
    init = ('/init', {'graph_id': graph}) if surface == 'general_faq' else (
        '/application/init', {'graph_id': graph, 'demo_continue': True})
    try:
        initial = _read_response(session.post(base + init[0], json=init[1], timeout=timeout))
        fields = _establish_field(session, base, initial, setup)
        turns = [_establish_turn(session, base, surface, turn, setup.get('target_field'))
                 for turn in setup.get('prior_turns', [])]
        result['setup_evidence'] = {'form': fields, 'turns': turns}
    except (ValueError, TypeError, KeyError) as exc:
        result['error'] = str(exc)[:100]
        return result
    result['setup_status'] = 'established'
    if snapshot is not None:
        result['form_before'] = snapshot(session, base)
    data = None
    for step in steps:
        try:
            if 'require_status' in step:
                if data is None or data.get('status') != step['require_status']:
                    raise ValueError('required prior status was not observed')
                result['steps'].append({'input': step, 'observed': visible(data)})
                continue
            if 'message' in step:
                endpoint = '/chat' if surface == 'general_faq' else '/application/ask'
                body = {'message': step['message']}
                if setup.get('target_field'):
                    body['scope'] = 'field'
            else:
                if data is None:
                    raise ValueError('choice has no preceding response')
                value = step.get('select')
                if 'select_label' in step:
                    options = (data.get('candidates') or []) if surface == 'application_help' else ((data.get('prompt') or {}).get('options') or [])
                    label_key, value_key = ('question', 'candidate_key') if surface == 'application_help' else ('label', 'value')
                    matches = [c.get(value_key) for c in options if isinstance(c, dict) and isinstance(c.get(label_key), str) and step['select_label'].casefold() in c[label_key].casefold()]
                    if len(matches) != 1 or not isinstance(matches[0], str):
                        raise ValueError('requested label was not uniquely displayed')
                    value = matches[0]
                endpoint, body = select_request(surface, data, value)
            started = time.monotonic()
            data = _read_response(session.post(base + endpoint, json=body, timeout=timeout))
            result['steps'].append({'input': step, 'observed': visible(data),
                                    'latency_seconds': round(time.monotonic() - started, 3)})
        except requests.RequestException as exc:
            result['sequence_status'] = 'error'
            result['error'] = type(exc).__name__
            break
        except (ValueError, TypeError, KeyError) as exc:
            result['sequence_status'] = 'inconclusive'
            result['error'] = str(exc)[:100]
            break
    else:
        result['sequence_status'] = 'complete'
    if snapshot is not None:
        result['form_after'] = snapshot(session, base)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cases', required=True)
    p.add_argument('--ids', required=True)
    p.add_argument('--graph', required=True)
    p.add_argument('--base', default='http://127.0.0.1:8080')
    p.add_argument('--output', required=True)
    p.add_argument('--repeat', type=int, default=1)
    p.add_argument('--timeout', type=float, default=30)
    args = p.parse_args()
    _, cases = load_cases(args.cases)
    ids = args.ids.split(',')
    if not args.graph.isdigit() or len(ids) != len(set(ids)) or any(i not in cases for i in ids):
        p.error('use a numeric graph ID and unique case IDs')
    if args.repeat < 1 or not 0 < args.timeout <= 120:
        p.error('repeat must be positive and timeout must be between 0 and 120 seconds')
    for i in ids:
        validate_setup(cases[i])
    data = {'metadata': {'date': datetime.now(timezone.utc).isoformat(), 'graph_revision': args.graph + '@unknown',
                         'observer_provenance': collect_local(), 'run_status': 'in_progress'}, 'observations': []}
    output = Path(args.output)
    with output.open('x', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    for case_id in ids:
        for repeat in range(1, args.repeat + 1):
            try:
                row = run_sequence(cases[case_id], args.graph, args.base.rstrip('/'), requests.Session, args.timeout)
            except requests.RequestException as exc:
                row = {'case_id': case_id, 'surface': cases[case_id]['surface'], 'setup_status': 'unknown',
                       'sequence_status': 'error', 'error': type(exc).__name__, 'steps': []}
            row['repeat'] = repeat
            data['observations'].append(row)
            save_progress(output, data)
            print(f'{case_id} r{repeat}: {row["sequence_status"]}', flush=True)
    data['metadata']['run_status'] = 'complete'
    save_progress(output, data)


if __name__ == '__main__':
    main()
