"""Capture staged synthetic cases against one already-running app, without loading .env.

Expected FAQ IDs are provisional test inputs: they guide a simulated user's selection
only when exactly one expected FAQ is actually offered. They are not correctness grades.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
import uuid

import requests

from evals.support.conversation_modes_paired import expand_case
from evals.support.conversation_poc_live import BoundedSession, select_request, visible
from evals.support.phase2_live import _answered_faq, _establish_field, _read_response, save_progress, validate_setup
from evals.support.phase2_observations import load_cases
from evals.support.phase2_provenance import collect_local


def _options(surface, data):
    if surface == 'application_help':
        return [c.get('candidate_key') for c in data.get('candidates', []) if isinstance(c, dict)]
    return [c.get('value') for c in (data.get('prompt') or {}).get('options', []) if isinstance(c, dict)]


def _diagnostic(session, base, timeout):
    """Opt-in release evidence restricted to non-secret configuration and state hashes."""
    raw = session.get(base + '/api/conversation/status', timeout=timeout)
    data = _read_response(raw)
    keys = ('interaction_id', 'simulation_id', 'registry_version', 'prompts_version', 'graph_id', 'graph_revision',
            'application_marking_version', 'field_id', 'runtime_started_at_utc', 'release_version',
            'runtime_source_sha256', 'runtime_source_matches_disk', 'loaded_registry_version', 'loaded_prompts_version')
    result = {key: data[key] for key in keys if key in data}
    setting_names = ('DEMO_VERSION', 'CONVERSATION_TURN_TIMEOUT_SECONDS',
                     'CONVERSATION_MODEL_MAX_ATTEMPTS', 'FAQ_INTERNAL_CANDIDATES',
                     'FAQ_MATCH_MODEL', 'FAQ_MATCH_TIMEOUT_SECONDS',
                     'DECISIONS_TIMEOUT_SECONDS', 'LLM_PROVIDER', 'OPENROUTER_MODEL',
                     'OPENROUTER_PROVIDER', 'OPENROUTER_DECISIONS_MODEL',
                     'OPENROUTER_DECISIONS_PROVIDER', 'OPENROUTER_REASONING_EFFORT')
    result['settings'] = {key: data['settings'][key] for key in setting_names
                          if key in data.get('settings', {})}
    if data.get('reasoning_policy') in ('disabled_with_metadata_preflight', 'explicit_per_role_with_metadata_preflight', 'baseline_unspecified'):
        result['reasoning_policy'] = data['reasoning_policy']
    for section, names in (
            ('last_search', ('turn', 'decision', 'retrieved', 'contract_version', 'catalogue_version', 'index_version')),
            ('interpretation', ('status', 'turn', 'schema_version', 'intent', 'scope', 'search_behavior', 'correction_scope',
                                'context_references', 'language'))):
        raw_section = data.get(section)
        if not isinstance(raw_section, dict):
            continue
        safe = {}
        for name in names:
            value = raw_section.get(name)
            if type(value) is int or isinstance(value, str) and len(value) <= 500:
                safe[name] = value
            elif name in ('retrieved', 'context_references') and isinstance(value, list) and len(value) <= 55:
                if all(isinstance(item, str) and len(item) <= 200 for item in value):
                    safe[name] = value
        result[section] = safe
    return result


def _prerequisites(case):
    """Validate declarative dependencies without interpreting semantic prose."""
    turns = case['turns']
    review = case.get('reviewed_semantics', {})
    if not isinstance(review, dict):
        raise ValueError('reviewed_semantics must be an object')
    requirements = review.get('prerequisites', [])
    targets = review.get('target_turns', [])
    if not isinstance(requirements, list) or not isinstance(targets, list):
        raise ValueError('prerequisites and target_turns must be lists')
    if any(type(n) is not int or not 1 <= n <= len(turns) for n in targets):
        raise ValueError('invalid prerequisite target turn')
    result = []
    for requirement in requirements:
        if not isinstance(requirement, dict):
            raise ValueError('invalid prerequisite')
        n, kind = requirement.get('after_turn'), requirement.get('kind')
        if (type(n) is not int or not 1 <= n < len(turns)
                or kind not in ('displayed_answer', 'actual_pending_clarification')
                or not targets or any(target <= n for target in targets)):
            raise ValueError('invalid prerequisite kind or turn ordering')
        if kind == 'displayed_answer':
            expected = turns[n - 1].get('expect', {}).get('answer', [])
            if not isinstance(expected, list) or not expected or any(not isinstance(x, str) or not x for x in expected):
                raise ValueError('displayed answer prerequisite needs provisional expected IDs')
        result.append({'after_turn': n, 'kind': kind, 'target_turns': targets})
    for index, turn in enumerate(turns):
        pending = turn.get('requires_pending_clarification', False)
        if type(pending) is not bool or (pending and index == 0):
            raise ValueError('invalid requires_pending_clarification')
        if pending and not any(r['kind'] == 'actual_pending_clarification' and
                               r['after_turn'] == index and index + 1 in r['target_turns'] for r in result):
            result.append({'after_turn': index, 'kind': 'actual_pending_clarification',
                           'target_turns': [index + 1]})
    return result


def _assess_prerequisite(requirement, observations):
    n, kind = requirement['after_turn'], requirement['kind']
    evidence = observations[n - 1]
    if kind == 'displayed_answer':
        status = 'established' if evidence.get('expected_answer_established') else 'missing'
    else:
        response = evidence['events'][-1]['response']
        # faq_none can contain a free-text clarification without a choice prompt.
        status = ('review_required' if response.get('status') in
                  ('reference_clarify', 'faq_reference_clarify', 'faq_none') else 'missing')
    return {'after_turn': n, 'kind': kind, 'status': status}


def run_case(case, graph, base, factory=requests.Session, timeout=120, diagnostics=False):
    surface = 'general_faq' if case['surface'] == 'faq' else 'application_help'
    session = BoundedSession(factory(), timeout)
    session.headers['X-Session-ID'] = 'staged-' + uuid.uuid4().hex
    row = {'case_id': case['id'], 'source_case_id': case.get('source_case_id', case['id']),
           'surface': surface, 'setup_status': 'inconclusive', 'sequence_status': 'not_started',
           'semantic_review': 'unreviewed', 'turns': []}
    try:
        requirements = _prerequisites(case)
    except (ValueError, TypeError, KeyError) as exc:
        row['error'] = str(exc)[:120]
        return row
    row['prerequisite_assessments'] = []
    row['operational_failures'] = []
    init_path = '/init' if surface == 'general_faq' else '/application/init'
    init_body = {'graph_id': graph}
    if surface == 'application_help':
        init_body['demo_continue'] = True
    try:
        initial = _read_response(session.post(base + init_path, json=init_body, timeout=timeout))
        row['simulation_id'] = initial.get('simulation_id')
        setup = dict(case.get('setup') or {})
        if case.get('field'):
            setup['target_field'] = case['field']
        validate_setup(dict(case, surface=surface, setup=setup))
        row['field_evidence'] = _establish_field(session, base, initial, setup)
    except (ValueError, TypeError, KeyError) as exc:
        row['error'] = str(exc)[:120]
        return row
    if diagnostics:
        row['runtime_metadata'] = _diagnostic(session, base, timeout)
    row['setup_status'] = 'established'
    prior_established = False
    for turn_number, turn in enumerate(case['turns'], 1):
        assessments = [_assess_prerequisite(r, row['turns']) for r in requirements
                       if turn_number in r['target_turns']]
        for assessment in assessments:
            assessment['target_turn'] = turn_number
        row['prerequisite_assessments'].extend(assessments)
        if any(a['status'] == 'missing' for a in assessments):
            row['sequence_status'] = 'inconclusive'
            row['error'] = 'required prerequisite was not observed'
            break
        if turn.get('followup') is True and not prior_established:
            row['sequence_status'] = 'inconclusive'
            row['error'] = 'required preceding FAQ answer was not established'
            break
        observed = {'message': turn['message'], 'events': [], 'prior_context_verified': prior_established}
        row['turns'].append(observed)
        try:
            if diagnostics:
                observed['state_before'] = _diagnostic(session, base, timeout)
            start = time.monotonic()
            body = {'message': turn['message']}
            if setup.get('target_field'):
                body['scope'] = 'field'
            path = '/chat' if surface == 'general_faq' else '/application/ask'
            data = _read_response(session.post(base + path, json=body, timeout=timeout))
            observed['events'].append({'action': 'message', 'response': visible(data),
                                       'latency_seconds': round(time.monotonic() - start, 3)})
            if surface == 'general_faq' and data.get('status') == 'scope_check' and '1' in _options(surface, data):
                path, body = select_request(surface, data, '1')
                start = time.monotonic()
                data = _read_response(session.post(base + path, json=body, timeout=timeout))
                observed['events'].append({'action': 'confirm_scope', 'response': visible(data),
                                           'latency_seconds': round(time.monotonic() - start, 3)})
            # Explicit fictional user selections are grounded in the most recent
            # displayed prompt. Labels must match uniquely; never invent an option.
            labels = turn.get('select_labels', [])
            if not isinstance(labels, list) or len(labels) > 6 or any(
                    not isinstance(label, str) or not label.strip() for label in labels):
                raise ValueError('select_labels must contain at most six nonempty displayed labels')
            for label in labels:
                options = (data.get('candidates') or []) if surface == 'application_help' else ((data.get('prompt') or {}).get('options') or [])
                label_key, value_key = ('question', 'candidate_key') if surface == 'application_help' else ('label', 'value')
                matches = [option.get(value_key) for option in options if isinstance(option, dict)
                           and isinstance(option.get(label_key), str)
                           and label.casefold() == option[label_key].strip().casefold()]
                if len(matches) != 1 or not isinstance(matches[0], str):
                    raise ValueError('clarification label was not uniquely displayed')
                path, body = select_request(surface, data, matches[0])
                start = time.monotonic()
                data = _read_response(session.post(base + path, json=body, timeout=timeout))
                observed['events'].append({'action': 'select_displayed_label', 'selected_label': label,
                                           'response': visible(data),
                                           'latency_seconds': round(time.monotonic() - start, 3)})
            expected = turn.get('expect', {}).get('answer', [])
            if not isinstance(expected, list) or any(not isinstance(x, str) for x in expected):
                raise ValueError('invalid provisional expected FAQ IDs')
            offered = set(_options(surface, data))
            matches = [faq for faq in expected if faq in offered]
            if _answered_faq(data) is None and len(matches) == 1:
                path, body = select_request(surface, data, matches[0])
                start = time.monotonic()
                data = _read_response(session.post(base + path, json=body, timeout=timeout))
                observed['events'].append({'action': 'select_provisional_expected', 'selected_id': matches[0],
                                           'response': visible(data),
                                           'latency_seconds': round(time.monotonic() - start, 3)})
            prior_established = _answered_faq(data) in expected and bool(expected)
            observed['expected_answer_established'] = prior_established
            if diagnostics:
                observed['state_after'] = _diagnostic(session, base, timeout)
                before_hash = observed['state_before'].get('application_marking_version')
                after_hash = observed['state_after'].get('application_marking_version')
                observed['application_marking_unchanged'] = (before_hash == after_hash) if before_hash and after_hash else None
            if setup.get('target_field'):
                observed['field_after'] = (data.get('field') or {}).get('id')
                observed['field_unchanged'] = observed['field_after'] == setup['target_field']
            if setup.get('target_field') and (data.get('field') or {}).get('id') != setup['target_field']:
                raise ValueError('form field was not verified after Help turn')
        except requests.RequestException as exc:
            row['sequence_status'], row['error'] = 'error', type(exc).__name__
            row['operational_failures'].append({'turn': turn_number, 'error': type(exc).__name__})
            break
        except (ValueError, TypeError, KeyError) as exc:
            row['sequence_status'], row['error'] = 'inconclusive', str(exc)[:120]
            break
    else:
        row['sequence_status'] = ('inconclusive' if any(
            a['status'] == 'review_required' for a in row['prerequisite_assessments']) else 'complete')
    for index, observed in enumerate(row['turns'], 1):
        for event in observed['events']:
            response = event['response']
            if (response.get('status') in ('unavailable', 'faq_unavailable', 'recovery_required')
                    or response.get('failure') or response.get('recovery_required')):
                row['operational_failures'].append({'turn': index, 'action': event['action'],
                                                    'status': response.get('status')})
    return row


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cases', required=True)
    p.add_argument('--split', required=True, choices=('dev', 'calibration', 'heldout'))
    p.add_argument('--ids', required=True, help='comma-separated source IDs')
    p.add_argument('--graph', required=True)
    p.add_argument('--base', default='http://127.0.0.1:8080')
    p.add_argument('--output', required=True)
    p.add_argument('--timeout', type=float, default=120)
    p.add_argument('--diagnostics', action='store_true', help='read safe V3 configuration and application-state hashes')
    args = p.parse_args()
    _, cases = load_cases(args.cases)
    ids = args.ids.split(',')
    if (not args.graph.isdigit() or not 0 < args.timeout <= 120 or len(set(ids)) != len(ids)
            or any(i not in cases or cases[i].get('split') != args.split for i in ids)):
        p.error('specify a numeric graph, valid timeout and unique IDs from the requested split')
    expanded = [variant for case_id in ids for variant in expand_case(cases[case_id])]
    output = Path(args.output)
    result = {'metadata': {'date': datetime.now(timezone.utc).isoformat(),
                           'graph_revision': args.graph + '@unknown', 'mode': 'unverified',
                           'case_sha256': hashlib.sha256(Path(args.cases).read_bytes()).hexdigest(),
                           'split': args.split, 'observer_provenance': collect_local(),
                           'run_status': 'in_progress'}, 'observations': []}
    with output.open('x', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    for case in expanded:
        try:
            row = run_case(case, args.graph, args.base.rstrip('/'), timeout=args.timeout, diagnostics=args.diagnostics)
        except requests.RequestException as exc:
            row = {'case_id': case['id'], 'sequence_status': 'error', 'error': type(exc).__name__}
        result['observations'].append(row)
        save_progress(output, result)
        print(f'{case["id"]}: {row["sequence_status"]}', flush=True)
    result['metadata']['run_status'] = 'complete'
    save_progress(output, result)


if __name__ == '__main__':
    main()
