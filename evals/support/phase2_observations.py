"""Summarize reviewed synthetic observations without grading provisional labels.

Input is a JSON object with `metadata` and an `observations` list. See the Phase 2 protocol.
This tool does not run the app, load .env, call a model, or infer semantic correctness.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import statistics

OUTCOMES = {'answer', 'confirm', 'options', 'clarify', 'related', 'field_help', 'not_covered',
            'out_of_scope', 'handover', 'unavailable', 'same_faq', 'error', 'unknown'}
SURFACES = {'general_faq', 'application_help'}
PROVENANCE_FIELDS = ('code_revision', 'working_tree_hash', 'graph_revision', 'corpus_hash', 'model',
                     'prompt_version', 'registry_version', 'thresholds', 'mode', 'provider', 'date')


def provenance_gaps(metadata):
    """Separate absent fields from explicitly unknown or unverified values."""
    missing, unknown = [], []
    for name in PROVENANCE_FIELDS:
        value = metadata.get(name)
        if value is None or value == '' or value == {}:
            missing.append(name)
        elif isinstance(value, str) and (value.casefold() in {'unknown', 'unavailable', 'unverified'}
                                         or value.casefold().endswith('@unknown')
                                         or 'not independently verified' in value.casefold()):
            unknown.append(name)
    return missing, unknown


def load_cases(path):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    cases = data.get('cases')
    if not isinstance(cases, list) or any(not isinstance(c, dict) or not c.get('id') for c in cases):
        raise ValueError('case file must contain cases with IDs')
    by_id = {c['id']: c for c in cases}
    if len(by_id) != len(cases):
        raise ValueError('duplicate case ID')
    return data, by_id


def validate(data, cases):
    if not isinstance(data, dict) or not isinstance(data.get('metadata'), dict):
        raise ValueError('metadata object is required')
    observations = data.get('observations')
    if not isinstance(observations, list):
        raise ValueError('observations must be a list')
    seen = set()
    for o in observations:
        if not isinstance(o, dict) or o.get('case_id') not in cases:
            raise ValueError('unknown or missing case ID')
        repeat = o.get('repeat')
        if not isinstance(repeat, int) or isinstance(repeat, bool) or repeat < 1:
            raise ValueError('repeat must be a positive integer')
        key = (o['case_id'], repeat)
        if key in seen:
            raise ValueError('duplicate case and repeat')
        seen.add(key)
        if o.get('surface') not in SURFACES or o['surface'] != cases[o['case_id']].get('surface'):
            raise ValueError('surface does not match case')
        if o.get('outcome') not in OUTCOMES:
            raise ValueError('unknown outcome; record unknown when evidence is insufficient')
        for name in ('ranked_ids', 'exposed_ids', 'shown_ids'):
            value = o.get(name)
            if value is not None and (not isinstance(value, list) or any(not isinstance(x, str) for x in value)):
                raise ValueError(f'{name} must be a list of IDs or null')
        answerability = o.get('answerability')
        if answerability is not None and (not isinstance(answerability, dict)
                                          or any(not isinstance(k, str) or v not in ('answers', 'related', 'unknown')
                                                 for k, v in answerability.items())):
            raise ValueError('answerability must map IDs to observed tiers or be null')
        latency = o.get('latency_seconds')
        if latency is not None and (isinstance(latency, bool) or not isinstance(latency, (int, float))
                                    or not 0 <= latency < float('inf')):
            raise ValueError('latency_seconds must be nonnegative and finite or null')
    return observations


def report(case_path, data):
    case_data, cases = load_cases(case_path)
    rows = validate(data, cases)
    outcomes = Counter(o['outcome'] for o in rows)
    latencies = [o['latency_seconds'] for o in rows if o.get('latency_seconds') is not None]
    missing, unknown = provenance_gaps(data['metadata'])
    digest = hashlib.sha256(Path(case_path).read_bytes()).hexdigest()
    lines = ['# Phase 2 synthetic observations', '',
             '**Descriptive only:** draft labels and output categories are not correctness or legal assessments.', '',
             f'Case file SHA-256: `{digest}`; review status: `{case_data.get("review_status", "unknown")}`.',
             f'Observations: {len(rows)}; unique cases: {len({o["case_id"] for o in rows})}.',
             'Missing provenance: ' + (', '.join(missing) if missing else 'none recorded as missing') + '.',
             'Explicitly unknown or unverified provenance: ' + (', '.join(unknown) if unknown else 'none recorded')
             + '.', '',
             '| Outcome | Count |', '|---|---:|']
    lines.extend(f'| {name} | {count} |' for name, count in sorted(outcomes.items()))
    lines += ['', f'Latency samples: {len(latencies)}; median: '
              + (f'{statistics.median(latencies):.2f} s.' if latencies else 'unavailable.'),
              '', '| Stage | Observations with data |', '|---|---:|']
    for name, label in [('ranked_ids', 'Pre-filter ranking'), ('exposed_ids', 'Exposed candidates'),
                        ('shown_ids', 'Displayed FAQ IDs')]:
        lines.append(f'| {label} | {sum(o.get(name) is not None for o in rows)} / {len(rows)} |')
    lines.append(f'| Answerability tiers | {sum(o.get("answerability") is not None for o in rows)} / {len(rows)} |')
    lines += ['', '| Case | Repeat | Surface | Observed outcome | Displayed IDs |', '|---|---:|---|---|---|']
    for o in rows:
        shown = o.get('shown_ids')
        label = 'unavailable' if shown is None else ', '.join(shown) if shown else '(none)'
        label = label.replace('|', '\\|').replace('\n', ' ')
        case_id = str(o['case_id']).replace('|', '\\|').replace('\n', ' ')
        lines.append(f'| {case_id} | {o["repeat"]} | {o["surface"]} | {o["outcome"]} | {label} |')
    lines += ['', 'Semantic correctness, answerability, source support, citation quality and cost require '
              'separate evidence and human review; they are not inferred from these counts.', '']
    return '\n'.join(lines)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cases', required=True)
    p.add_argument('--observations', required=True)
    p.add_argument('--report', required=True, help='new output file; existing files are not overwritten')
    args = p.parse_args()
    data = json.loads(Path(args.observations).read_text(encoding='utf-8'))
    text = report(args.cases, data)
    with Path(args.report).open('x', encoding='utf-8') as f:
        f.write(text)
    print(f'Wrote descriptive report to {args.report}')


if __name__ == '__main__':
    main()
