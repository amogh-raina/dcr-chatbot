"""Resumable staged synthetic live regression; never loads dotenv or calls models directly.

A split is an explicit run boundary. Calibration/heldout require operator freeze approval.
Provisional labels guide only selections actually offered by the app, never correctness grades.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, FIRST_COMPLETED, wait
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import time
import uuid

import requests

from evals.support.conversation_modes_paired import expand_case
from evals.support.phase2_live import save_progress
from evals.support.phase2_observations import load_cases
from evals.runners.staged_live import run_case, _diagnostic
from evals.support.conversation_poc_live import BoundedSession
from evals.support.phase2_live import _read_response

DEFAULT_FILES = tuple(f'evals/cases/staged_synthetic_v1/{name}.json'
                      for name in ('standalone', 'multiturn', 'negative_edge'))


def plan_jobs(files, split, priority=()):
    jobs, hashes, cases = [], {}, []
    for source in files:
        path = Path(source)
        hashes[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
        _, by_id = load_cases(path)
        cases.extend(dict(case, source_file=str(path)) for case in by_id.values() if case.get('split') == split)
    if len({case['id'] for case in cases}) != len(cases):
        raise ValueError('case IDs must be unique across source files')
    if any(case_id not in {c['id'] for c in cases} for case_id in priority):
        raise ValueError('priority IDs must belong to the selected split')
    order = {case_id: index for index, case_id in enumerate(priority)}
    cases.sort(key=lambda case: order.get(case['id'], len(order)))
    for case in cases:
        for variant in expand_case(case):
            jobs.append(dict(variant, source_case_id=case['id']))
    return jobs, hashes, len(cases)


def source_provenance(root=Path('.')):
    """Hash executable source and prompts, excluding credentials and private traces."""
    root = Path(root)
    files = [root / name for name in ('app.py', 'requirements.txt', 'requirements-runtime.lock',
                                      'config/release.json', 'faq_search/requirements.txt')]
    for directory, suffix in (('dcrai', '*.py'), ('faq_search', '*.py'), ('prompts', '*.txt')):
        files.extend((root / directory).rglob(suffix))
    files.extend(root / name for name in ('evals/runners/openrouter_regression_live.py', 'evals/runners/staged_live.py',
                                          'evals/support/conversation_poc_live.py', 'evals/support/phase2_live.py',
                                          'evals/support/conversation_modes_paired.py'))
    hashes = {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
              for path in sorted(files) if path.is_file()}
    digest = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    return {'sha256': digest, 'files_sha256': hashes}


def observed_configuration(metadata):
    return {key: metadata[key] for key in ('registry_version', 'prompts_version', 'graph_id',
                                          'graph_revision', 'release_version', 'settings', 'reasoning_policy',
                                          'runtime_source_sha256', 'runtime_source_matches_disk',
                                          'loaded_registry_version', 'loaded_prompts_version') if key in metadata}


def preflight(base, graph, timeout):
    session = BoundedSession(requests.Session(), timeout)
    session.headers['X-Session-ID'] = 'luna-regression-preflight-' + uuid.uuid4().hex
    _read_response(session.post(base.rstrip('/') + '/init', json={'graph_id': str(graph)}, timeout=timeout))
    diagnostic = _diagnostic(session, base.rstrip('/'), timeout)
    if (diagnostic.get('settings', {}).get('CONVERSATION_RELIABILITY_V1')
            or 'runtime_source_matches_disk' in diagnostic) and diagnostic.get('runtime_source_matches_disk') is not True:
        raise ValueError('Running application does not match the current source')
    return observed_configuration(diagnostic)


def trace_metadata(row, directory='traces/interactions'):
    """Read only this newly created fictional session's exact trace ID, metadata only."""
    interaction = (row.get('runtime_metadata') or {}).get('interaction_id')
    if not isinstance(interaction, str) or not re.fullmatch(r'[0-9a-f]{32}', interaction):
        return {'status': 'unavailable', 'calls': []}
    path = Path(directory) / (interaction + '.jsonl')
    calls = []
    try:
        for line in path.read_text(encoding='utf-8').splitlines():
            item = json.loads(line)
            if item.get('interaction_id') != interaction:
                raise ValueError('trace session mismatch')
            if item.get('kind') != 'turn':
                continue
            for call in item.get('calls', []):
                keys = ('api', 'name', 'model', 'actual_model', 'provider', 'requested_model',
                        'requested_route', 'reasoning_requested', 'status', 'attempts', 'attempt',
                        'error_code', 'failure_stage', 'retryable', 'latency_s')
                record = {key: call[key] for key in keys if key in call}
                record['turn'] = item.get('turn')
                record['usage'] = {key: value for key, value in (call.get('usage') or {}).items()
                                   if key in ('input_tokens', 'output_tokens', 'total_tokens', 'reasoning_tokens', 'cost')
                                   and type(value) in (int, float) and value >= 0}
                calls.append(record)
    except (OSError, ValueError, TypeError):
        return {'status': 'unavailable_or_incomplete', 'interaction_id': interaction, 'calls': calls}
    return {'status': 'observed', 'interaction_id': interaction, 'calls': calls}


def execute(case, graph, base, timeout, runner=run_case):
    started = time.monotonic()
    try:
        row = runner(case, graph, base, timeout=timeout, diagnostics=True)
    except (requests.RequestException, ValueError, TypeError, KeyError) as error:
        row = {'case_id': case['id'], 'source_case_id': case['source_case_id'],
               'sequence_status': 'error', 'error': type(error).__name__}
    row['source_file'] = case['source_file']
    row['elapsed_seconds'] = round(time.monotonic() - started, 3)
    row['trace_metadata'] = trace_metadata(row)
    return row


def summary(data):
    rows = data['observations']
    calls = [call for row in rows for call in row.get('trace_metadata', {}).get('calls', [])]
    return {'attempted_case_units': len({r.get('source_case_id', r['case_id']) for r in rows}),
            'attempted_variants': len(rows),
            'executed_typed_turns': sum(len(r.get('turns', [])) for r in rows),
            'model_calls_observed': len(calls),
            'typed_decision_calls_observed': sum(c.get('api') == 'openrouter_decisions' for c in calls),
            'reported_cost': (round(sum(c.get('usage', {}).get('cost', 0) for c in calls), 8)
                              if any('cost' in c.get('usage', {}) for c in calls) else None),
            'calls_with_reported_cost': sum('cost' in c.get('usage', {}) for c in calls),
            'error_variants': sum(r.get('sequence_status') == 'error' for r in rows),
            'inconclusive_variants': sum(r.get('sequence_status') == 'inconclusive' for r in rows)}


def run(files, split, graph, base, output, workers=2, timeout=120, resume=False,
        limit=None, priority=(), runner=execute, stop_file=None, runtime_metadata=None, provenance=None):
    if workers not in (1, 2) or not str(graph).isdigit() or not 0 < timeout <= 120:
        raise ValueError('use numeric graph, 1–2 workers and timeout up to 120 seconds')
    jobs, hashes, case_count = plan_jobs(files, split, priority)
    manifest = {'files_sha256': hashes, 'split': split, 'graph': str(graph), 'base': base.rstrip('/'),
                'operational_failure_stop_after': 3,
                'case_units': case_count, 'expanded_variants': len(jobs),
                'planned_typed_turns': sum(len(job['turns']) for job in jobs),
                'source_provenance': provenance, 'running_configuration': runtime_metadata}
    output = Path(output)
    if resume:
        data = json.loads(output.read_text(encoding='utf-8'))
        if data['metadata']['manifest'] != manifest:
            raise ValueError('resume manifest differs from original run')
    else:
        data = {'metadata': {'started_at': datetime.now(timezone.utc).isoformat(), 'manifest': manifest,
                             'synthetic': True, 'label_policy': 'provisional; semantic review required',
                             'run_status': 'in_progress'}, 'observations': []}
        with output.open('x', encoding='utf-8') as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
    done = {row['case_id'] for row in data['observations']}
    remaining = [job for job in jobs if job['id'] not in done]
    if limit is not None:
        if limit < 1:
            raise ValueError('limit must be positive')
        remaining = remaining[:limit]
    data['metadata']['run_status'] = 'in_progress'
    save_progress(output, data)
    queue = iter(remaining)
    drift_detected = False
    operational_stop = False
    operational_streak = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = {}
        def schedule_next():
            if operational_stop or drift_detected or stop_file and Path(stop_file).exists():
                return
            job = next(queue, None)
            if job is not None:
                pending[pool.submit(runner, job, str(graph), base.rstrip('/'), timeout)] = job
        for _ in range(workers):
            schedule_next()
        while pending:
            completed, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in completed:
                pending.pop(future)
                row = future.result()
                if runtime_metadata is not None and row.get('runtime_metadata'):
                    row['configuration_matches_manifest'] = observed_configuration(row['runtime_metadata']) == runtime_metadata
                    if row['configuration_matches_manifest'] is False:
                        drift_detected = True
                if provenance is not None and source_provenance()['sha256'] != provenance['sha256']:
                    drift_detected = True
                data['observations'].append(row)
                operational_streak = (operational_streak + 1
                                      if row.get('operational_failures') or row.get('sequence_status') == 'error'
                                      else 0)
                if operational_streak >= 3:
                    operational_stop = True
                    data['metadata']['stop_reason'] = 'three consecutive operationally failed cases'
                data['summary'] = summary(data)
                save_progress(output, data)
                print(json.dumps(dict(case_id=row['case_id'], status=row.get('sequence_status'), **data['summary'])), flush=True)
                schedule_next()
    data['metadata']['run_status'] = ('operational_failure_checkpoint' if operational_stop else
                                      'configuration_drift' if drift_detected else
                                      'complete' if len(data['observations']) == len(jobs) else 'checkpointed')
    data['summary'] = summary(data)
    save_progress(output, data)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--split', required=True, choices=('dev', 'calibration', 'heldout'))
    parser.add_argument('--freeze-approved', action='store_true', help='operator confirms root authorized frozen evaluation')
    parser.add_argument('--base', default='http://127.0.0.1:8089')
    parser.add_argument('--graph', default='2014118')
    parser.add_argument('--output', required=True)
    parser.add_argument('--workers', type=int, default=2)
    parser.add_argument('--timeout', type=float, default=120)
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--limit', type=int)
    parser.add_argument('--priority', default='')
    parser.add_argument('--stop-file', help='finish in-flight cases then checkpoint when this file exists')
    args = parser.parse_args()
    if args.split != 'dev' and not args.freeze_approved:
        parser.error('calibration/heldout require explicit frozen-configuration approval')
    run(DEFAULT_FILES, args.split, args.graph, args.base, args.output, args.workers, args.timeout,
        args.resume, args.limit, tuple(filter(None, args.priority.split(','))), stop_file=args.stop_file,
        runtime_metadata=preflight(args.base, args.graph, args.timeout), provenance=source_provenance())


if __name__ == '__main__':
    main()
