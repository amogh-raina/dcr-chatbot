"""Capture paired fictional journeys against three independently configured app instances.

This driver does not start or configure services, read dotenv, modify DCR, or grade answers.
Mode labels are operator-supplied and remain unverified until independently checked.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import itertools
import json
from pathlib import Path
from urllib.parse import urlsplit

import requests

from evals.support.conversation_poc_live import run_sequence
from evals.support.phase2_live import save_progress, validate_setup
from evals.support.phase2_observations import load_cases
from evals.support.phase2_provenance import collect_local

MODES = ('normal', 'turn_context_v1', 'conversation_v2')


def expand_case(case):
    """Run independent language alternatives as separate sessions, not a single chat."""
    if case.get('surface') in ('faq', 'help') and len(case.get('turns', [])) > 1 and 'execution' not in case:
        raise ValueError('staged multi-turn case requires an explicit execution type')
    execution = case.get('execution', 'sequential')
    if execution == 'sequential':
        return [case]
    if execution == 'independent_turns':
        groups = [[turn] for turn in case.get('turns', [])]
    elif execution == 'alternatives':
        alternatives = case.get('alternatives')
        if not isinstance(alternatives, list):
            raise ValueError('alternatives must be an explicit list')
        groups = [alternative.get('turns') if isinstance(alternative, dict) else None
                  for alternative in alternatives]
    else:
        raise ValueError('unknown staged execution type')
    if not groups or any(not isinstance(group, list) or not group for group in groups):
        raise ValueError('each independent scenario must contain turns')
    return [dict(case, id=f'{case["id"]}#alternative{index}', turns=group,
                 execution='sequential', source_case_id=case['id'])
            for index, group in enumerate(groups, 1)]


def adapt_case(case):
    """Accept staged fictional cases without treating provisional labels as observations."""
    if case.get('surface') not in ('faq', 'help'):
        return case
    turns = case.get('turns')
    if not isinstance(turns, list) or not turns or any(
            not isinstance(t, dict) or not isinstance(t.get('message'), str) or not t['message'].strip()
            for t in turns):
        raise ValueError('staged case turns must contain nonempty messages')
    adapted = {'id': case['id'], 'surface': 'general_faq' if case['surface'] == 'faq' else 'application_help',
               'message': turns[0]['message'], 'steps': [{'message': t['message']} for t in turns]}
    if case.get('field'):
        if not isinstance(case['field'], str) or not case['field'].startswith('Form0:'):
            raise ValueError('staged case field must be a concrete Form0 event ID; abstract fields are not live fixtures')
        adapted['setup'] = {'target_field': case['field']}
    return adapted


def validate_modes(modes):
    """Reject accidental comparisons to the same named app endpoint."""
    if not isinstance(modes, dict) or set(modes) != set(MODES):
        raise ValueError('mode URLs must specify exactly normal, turn_context_v1, conversation_v2')
    urls = [modes[mode].rstrip('/') if isinstance(modes[mode], str) else '' for mode in MODES]
    for url in urls:
        parsed = urlsplit(url)
        if (parsed.scheme != 'http' or parsed.hostname not in ('localhost', '127.0.0.1')
                or not parsed.port or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment):
            raise ValueError('mode URLs must be explicit local app endpoints')
    if len(set(urls)) != len(urls):
        raise ValueError('mode URLs must be distinct; manually verify the loaded configuration')
    return dict(zip(MODES, urls))


def schedule(ids, repeat):
    """Rotate six permutations over cases and repeats to reduce order effects."""
    if repeat < 1:
        raise ValueError('repeat must be positive')
    permutations = list(itertools.permutations(MODES))
    for case_index, case_id in enumerate(ids):
        for run in range(1, repeat + 1):
            order = permutations[(case_index * repeat + run - 1) % len(permutations)]
            for position, mode in enumerate(order, 1):
                yield case_id, run, mode, position


def run(cases, ids, graph, modes, repeat, timeout, output, case_file, runner=run_sequence):
    modes = validate_modes(modes)
    if not str(graph).isdigit() or not ids or len(ids) != len(set(ids)) or any(i not in cases for i in ids):
        raise ValueError('a numeric graph and unique known case IDs are required')
    if repeat < 1 or not 0 < timeout <= 120:
        raise ValueError('repeat must be positive and timeout must be between 0 and 120')
    expanded = [variant for case_id in ids for variant in expand_case(cases[case_id])]
    if len({case['id'] for case in expanded}) != len(expanded):
        raise ValueError('expanded scenario IDs must be unique')
    sources = {case['id']: case.get('source_case_id', case['id']) for case in expanded}
    cases = {case['id']: case for case in expanded}
    ids = list(cases)
    staged_ids = {case_id for case_id in ids if cases[case_id].get('surface') in ('faq', 'help')}
    cases = {case_id: adapt_case(cases[case_id]) for case_id in ids}
    for case_id in ids:
        validate_setup(cases[case_id])
    result = {'metadata': {'date': datetime.now(timezone.utc).isoformat(),
                           'graph_revision': str(graph) + '@unknown',
                           'case_sha256': hashlib.sha256(Path(case_file).read_bytes()).hexdigest(),
                           'mode_configuration': 'operator supplied; not independently verified',
                           'observer_provenance': collect_local(), 'run_status': 'in_progress'},
              'observations': []}
    output = Path(output)
    with output.open('x', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    for case_id, run_number, mode, position in schedule(ids, repeat):
        try:
            row = runner(cases[case_id], graph, modes[mode], requests.Session, timeout)
        except requests.RequestException as exc:
            row = {'case_id': case_id, 'surface': cases[case_id]['surface'],
                   'setup_status': 'unknown', 'sequence_status': 'error',
                   'error': type(exc).__name__, 'steps': []}
        if case_id in staged_ids:
            row['semantic_review'] = 'unreviewed'
            row['prior_context'] = ('unverified: later turns require inspection of earlier displayed responses'
                                    if len(cases[case_id]['steps']) > 1 else 'not applicable')
        row.update(mode=mode, repeat=run_number, order_position=position)
        row['source_case_id'] = sources[case_id]
        result['observations'].append(row)
        save_progress(output, result)
        print(f'{case_id} r{run_number} {mode}: {row["sequence_status"]}', flush=True)
    result['metadata']['run_status'] = 'complete'
    save_progress(output, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cases', required=True)
    parser.add_argument('--ids', required=True, help='comma-separated case IDs')
    parser.add_argument('--graph', required=True)
    parser.add_argument('--normal', required=True, help='local app URL, both flags off')
    parser.add_argument('--turn-context-v1', required=True, help='local app URL, only TURN_CONTEXT_V1 on')
    parser.add_argument('--conversation-v2', required=True, help='local app URL, only CONVERSATION_V2 on')
    parser.add_argument('--output', required=True)
    parser.add_argument('--repeat', type=int, default=1)
    parser.add_argument('--timeout', type=float, default=30)
    args = parser.parse_args()
    _, cases = load_cases(args.cases)
    modes = dict(zip(MODES, (args.normal, args.turn_context_v1, args.conversation_v2)))
    try:
        run(cases, args.ids.split(','), args.graph, modes, args.repeat, args.timeout, args.output, args.cases)
    except (ValueError, FileExistsError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
