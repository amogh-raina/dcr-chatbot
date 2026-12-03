"""Capture synthetic Phase 2 cases through an already-running demo.

Context must be established through explicit synthetic setup and verified responses.
Failures are not injected into live graphs. This driver never loads .env or grades results.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import time
import uuid

from evals.support.phase2_observations import load_cases, validate
from evals.support.phase2_provenance import collect_local


def save_progress(path, data):
    """Atomically update the output reserved by this run, including partial results."""
    path = Path(path)
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as f:
        temporary = f.name
        try:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write('\n')
        except BaseException:
            os.unlink(temporary)
            raise
    try:
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise


def classify(data, surface):
    """Map explicit response shape only; no semantic interpretation of response text."""
    if not isinstance(data, dict):
        return 'unknown', None
    if data.get('handover') or data.get('status') == 'handover':
        return 'handover', None
    if data.get('same_faq'):
        return 'same_faq', None
    status = data.get('status')
    mapping = {'unavailable': 'unavailable', 'faq_unavailable': 'unavailable',
               'no_match': 'not_covered', 'faq_no_match': 'not_covered',
               'out_of_scope': 'out_of_scope', 'faq_out_of_scope': 'out_of_scope',
               'confirm': 'confirm', 'faq_confirm': 'confirm', 'faq_related': 'related',
               'faq_clarify': 'options', 'answer': 'answer', 'rephrase': 'clarify'}
    if data.get('answered') is True:
        outcome = 'answer'
    elif status == 'options':
        outcome = 'related' if data.get('related') is True else 'options'
    else:
        outcome = mapping.get(status, 'unknown')
    ids = None
    if outcome == 'answer':
        answer = data.get('answer')
        faq_id = data.get('faq_id') or (answer.get('faq_id') if isinstance(answer, dict) else None)
        ids = [faq_id] if isinstance(faq_id, str) else None
    elif surface == 'application_help' and isinstance(data.get('candidates'), list):
        ids = [c['candidate_key'] for c in data['candidates']
               if isinstance(c, dict) and isinstance(c.get('candidate_key'), str)]
    elif surface == 'general_faq':
        prompt = data.get('prompt') if isinstance(data.get('prompt'), dict) else {}
        if isinstance(prompt.get('options'), list):
            ids = [c['value'] for c in prompt['options'] if isinstance(c, dict)
                   and isinstance(c.get('value'), str) and c['value'].startswith('FAQ_')]
    return outcome, ids


def visible_details(data, surface):
    """Capture only displayed option labels and handover text for later human review."""
    if surface == 'application_help':
        options = data.get('candidates')
        displayed = [{'id': c.get('candidate_key'), 'label': c.get('question')} for c in options
                     if isinstance(c, dict)] if isinstance(options, list) else None
    else:
        prompt = data.get('prompt') or {}
        options = prompt.get('options') if isinstance(prompt, dict) else None
        displayed = [{'id': c.get('value'), 'label': c.get('label')} for c in options
                     if isinstance(c, dict)] if isinstance(options, list) else None
    handover = data.get('handover')
    return displayed, handover.get('html') if isinstance(handover, dict) else None


def validate_setup(case):
    """Reject unsupported fixtures and incomplete context before any network action."""
    setup = case.get('setup') or {}
    if not isinstance(setup, dict) or set(setup) - {'form_answers', 'target_field', 'prior_turns'}:
        raise ValueError('unsupported setup or fixture')
    if any(isinstance(x, dict) and 'fixture' in x for x in case.get('context', [])):
        raise ValueError('failure or session fixtures cannot be injected live')
    if case.get('context') and not setup:
        raise ValueError('case context requires explicit verified setup')
    form = setup.get('form_answers', [])
    turns = setup.get('prior_turns', [])
    if not isinstance(form, list) or not isinstance(turns, list):
        raise ValueError('form_answers and prior_turns must be lists')
    if any(not isinstance(a, dict) or set(a) != {'field_id', 'value'}
           or not isinstance(a['field_id'], str) for a in form):
        raise ValueError('form setup requires field_id and value')
    if any(not isinstance(t, dict) or set(t) != {'message', 'expected_faq_id'}
           or not isinstance(t['message'], str) or not t['message'].strip()
           or not isinstance(t['expected_faq_id'], str) or not t['expected_faq_id'].startswith('FAQ_')
           for t in turns):
        raise ValueError('prior turns require a message and explicit expected FAQ ID')
    target = setup.get('target_field')
    if target is not None and (not isinstance(target, str) or not target.startswith('Form0:')):
        raise ValueError('target_field must be a Form0 event ID')
    if case['surface'] != 'application_help' and (form or target):
        raise ValueError('form setup is available only in application Help')
    if form and not target:
        raise ValueError('form answers require an explicit target field')
    for context in case.get('context', []):
        if not isinstance(context, dict) or set(context) - {'field', 'user', 'assistant', 'required_previous_faq'}:
            raise ValueError('unsupported contextual evidence')
        if context.get('field') and context['field'] != target:
            raise ValueError('context field does not match target field')
        if context.get('user') and not any(t['message'] == context['user'] and
                                           (not context.get('required_previous_faq') or
                                            t['expected_faq_id'] == context['required_previous_faq']) for t in turns):
            raise ValueError('context prior turn does not match setup')
        if context.get('assistant') and not context.get('user'):
            raise ValueError('assistant context requires a verified prior turn')
    return setup


def _read_response(response):
    if response.status_code != 200:
        raise ValueError(f'HTTP {response.status_code}')
    data = response.json()
    if not isinstance(data, dict):
        raise ValueError('response is not an object')
    return data


def _answered_faq(data):
    answer = data.get('answer')
    if data.get('answered') is True and isinstance(data.get('faq_response'), str) and data['faq_response'].strip():
        return data.get('faq_id')
    if (data.get('status') == 'answer' and isinstance(answer, dict)
            and isinstance(answer.get('html'), str) and answer['html'].strip()):
        return answer.get('faq_id')
    return None


def _establish_field(session, base, initial, setup):
    current = initial
    evidence = []
    for item in setup.get('form_answers', []):
        field = current.get('field') or {}
        if (current.get('status') != 'question' or field.get('id') != item['field_id']
                or field.get('type') == 'submit' or not current.get('prompt_id')):
            raise ValueError('form setup did not reach the expected non-submit field')
        current = _read_response(session.post(base + '/application/answer',
                                             json={'prompt_id': current['prompt_id'], 'value': item['value']},
                                             timeout=120))
        evidence.append({'field_id': item['field_id'], 'status': current.get('status')})
    target = setup.get('target_field')
    if target and (current.get('status') != 'question' or (current.get('field') or {}).get('id') != target):
        raise ValueError('requested form field was not reached')
    return evidence


def _establish_turn(session, base, surface, turn, target_field=None):
    endpoint = '/chat' if surface == 'general_faq' else '/application/ask'
    first = _read_response(session.post(base + endpoint, json={'message': turn['message']}, timeout=120))
    expected = turn['expected_faq_id']
    result = first
    if surface == 'general_faq' and result.get('status') == 'scope_check':
        prompt = result.get('prompt') or {}
        values = [str(c.get('value')) for c in prompt.get('options', []) if isinstance(c, dict)]
        if '1' not in values or not prompt.get('id'):
            raise ValueError('scope confirmation was not explicitly offered')
        result = _read_response(session.post(base + '/chat',
                                json={'action': 'reply', 'retrieval_prompt_id': prompt['id'], 'value': '1'},
                                timeout=120))
    if _answered_faq(result) != expected:
        if surface == 'application_help':
            choices = [c.get('candidate_key') for c in result.get('candidates', []) if isinstance(c, dict)]
            if expected not in choices or not result.get('match_id'):
                raise ValueError('expected prior FAQ was not explicitly offered')
            result = _read_response(session.post(base + '/application/confirm',
                                    json={'match_id': result['match_id'], 'candidate_key': expected}, timeout=120))
        else:
            prompt = result.get('prompt') or {}
            choices = [c.get('value') for c in prompt.get('options', []) if isinstance(c, dict)]
            if expected not in choices or not prompt.get('id'):
                raise ValueError('expected prior FAQ was not explicitly offered')
            result = _read_response(session.post(base + '/chat',
                                    json={'action': 'reply', 'retrieval_prompt_id': prompt['id'],
                                          'value': expected}, timeout=120))
    if _answered_faq(result) != expected:
        raise ValueError('expected prior FAQ answer was not shown')
    if target_field and (result.get('field') or {}).get('id') != target_field:
        raise ValueError('form field changed during prior Help turn')
    return {'message': turn['message'], 'expected_faq_id': expected, 'first_status': first.get('status'),
            'shown_status': result.get('status'), 'shown_answer': result.get('answer') or result.get('faq_response')}


def run_case(case, graph, base, session_factory, clock=time.monotonic, repeat=1):
    setup = validate_setup(case)
    surface = case['surface']
    session = session_factory()
    session.headers['X-Session-ID'] = 'phase2-' + uuid.uuid4().hex
    init = ('/init', {'graph_id': graph}) if surface == 'general_faq' else (
        '/application/init', {'graph_id': graph, 'demo_continue': True})
    endpoint = '/chat' if surface == 'general_faq' else '/application/ask'
    start = session.post(base + init[0], json=init[1], timeout=60)
    if start.status_code != 200:
        return {'case_id': case['id'], 'repeat': repeat, 'surface': surface, 'outcome': 'error',
                'error': f'initialization HTTP {start.status_code}', 'ranked_ids': None,
                'exposed_ids': None, 'shown_ids': None, 'latency_seconds': None}
    try:
        initial = _read_response(start)
        field_evidence = _establish_field(session, base, initial, setup)
        turn_evidence = [_establish_turn(session, base, surface, turn, setup.get('target_field'))
                         for turn in setup.get('prior_turns', [])]
    except (ValueError, TypeError, KeyError) as exc:
        return {'case_id': case['id'], 'repeat': repeat, 'surface': surface, 'outcome': 'unknown',
                'setup_status': 'inconclusive', 'error': str(exc)[:100], 'ranked_ids': None,
                'exposed_ids': None, 'shown_ids': None, 'latency_seconds': None}
    t = clock()
    try:
        body = {'message': case['message']}
        if setup.get('target_field'):
            body['scope'] = 'field'
        response = session.post(base + endpoint, json=body, timeout=120)
        elapsed = round(clock() - t, 3)
        if response.status_code != 200:
            raise ValueError(f'HTTP {response.status_code}')
        data = response.json()
        outcome, shown = classify(data, surface)
        displayed, handover_text = visible_details(data, surface)
        return {'case_id': case['id'], 'repeat': repeat, 'surface': surface, 'outcome': outcome,
                'status': data.get('status'), 'response': data.get('response'),
                'answer': data.get('answer'), 'faq_response': data.get('faq_response'),
                'displayed_options': displayed, 'handover_html': handover_text,
                'setup_status': 'established', 'setup_evidence': {'form': field_evidence, 'turns': turn_evidence},
                'ranked_ids': None, 'exposed_ids': None, 'shown_ids': shown,
                'latency_seconds': elapsed}
    except (ValueError, TypeError) as exc:
        return {'case_id': case['id'], 'repeat': repeat, 'surface': surface, 'outcome': 'error',
                'error': str(exc)[:100], 'ranked_ids': None, 'exposed_ids': None,
                'shown_ids': None, 'latency_seconds': round(clock() - t, 3)}


def main():
    import requests
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cases', required=True)
    p.add_argument('--ids', required=True, help='comma-separated synthetic case IDs')
    p.add_argument('--graph', required=True)
    p.add_argument('--base', default='http://127.0.0.1:8080')
    p.add_argument('--output', required=True, help='new JSON file; must not already exist')
    p.add_argument('--repeat', type=int, default=1, help='separate new sessions per case')
    args = p.parse_args()
    _, cases = load_cases(args.cases)
    ids = args.ids.split(',')
    if not args.graph.isdigit() or not ids or len(ids) != len(set(ids)) or any(i not in cases for i in ids):
        p.error('use a numeric graph ID and unique IDs from the case file')
    if args.repeat < 1:
        p.error('repeat must be positive')
    try:
        for i in ids:
            validate_setup(cases[i])
    except ValueError as exc:
        p.error(str(exc))
    if Path(args.output).exists():
        p.error('output already exists')
    rows = []
    data = {'metadata': {'graph_revision': f'{args.graph}@unknown', 'date': datetime.now(timezone.utc).isoformat(),
                         'mode': 'unknown', 'provider': 'running app; not independently verified',
                         'observer_provenance': collect_local(), 'run_status': 'in_progress'},
            'observations': rows}
    # Reserve exclusively before any model calls. Progress is then persisted after each case.
    with Path(args.output).open('x', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write('\n')
    for case_id in ids:
        for repeat in range(1, args.repeat + 1):
            try:
                row = run_case(cases[case_id], args.graph, args.base.rstrip('/'), requests.Session, repeat=repeat)
            except requests.RequestException as exc:
                row = {'case_id': case_id, 'repeat': repeat, 'surface': cases[case_id]['surface'], 'outcome': 'error',
                       'error': type(exc).__name__, 'ranked_ids': None, 'exposed_ids': None,
                       'shown_ids': None, 'latency_seconds': None}
            rows.append(row)
            validate(data, cases)
            save_progress(args.output, data)
            print(f'{case_id} r{repeat}: {row["outcome"]}', flush=True)
    validate(data, cases)
    data['metadata']['run_status'] = 'complete'
    save_progress(args.output, data)
    print(f'Synthetic observations saved to {args.output}', flush=True)


if __name__ == '__main__':
    main()
