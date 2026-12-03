"""Regrade a recorded historical Help follow-up result using the stored case labels."""
import argparse
import json
import os
import statistics
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
CASES = HERE / 'cases' / 'eval_followup_queries.json'


def outcome(run):
    r = run['result']
    if run['error']:
        return 'error', []
    if r.get('answered'):
        return 'answered', [r.get('faq_id')]
    if r.get('same_faq'):
        return 'same_faq', []
    if r.get('status') == 'faq_confirm':
        return 'confirm', [c['candidate_key'] for c in r.get('candidates', [])]
    if r.get('status') == 'faq_related':
        return 'related', [c['candidate_key'] for c in r.get('candidates', [])]
    if r.get('status') == 'faq_clarify':
        return 'options', [c['candidate_key'] for c in r.get('candidates', [])]
    if r.get('status') == 'faq_unavailable':
        return 'unavailable', []
    return 'no_match', []


def grade(case, kind, ids):
    expect = case['expect']
    if kind in ('error', 'unavailable'):
        return kind
    if 'answer' in expect:
        good = set(expect['answer'])
        if kind == 'answered':
            return 'correct' if ids[0] in good else 'WRONG'
        if kind == 'confirm':
            return 'confirm_right' if good & set(ids) else 'confirm_wrong'
        if kind in ('options', 'related'):
            return 'partial' if good & set(ids) else 'options_wrong'
        return 'missed'
    if 'same_or_answer' in expect:
        good = set(expect['same_or_answer'])
        if kind == 'same_faq' or (kind == 'answered' and ids[0] in good):
            return 'correct'
        if kind == 'answered':
            return 'WRONG'
        if kind == 'confirm':
            return 'confirm_right' if good & set(ids) else 'confirm_wrong'
        return 'partial' if kind in ('options', 'related') and good & set(ids) else 'missed'
    if kind == 'answered':
        return 'WRONG'
    if kind == 'confirm':
        return 'confirm_unneeded'
    return 'shown_options' if kind in ('options', 'related') else 'correct'


def sweep_context(rows, threshold):
    """Contextual detection at several thresholds, on cases labelled followup true/false."""
    lines = ['| DECISIONS_CONTEXT_MIN | follow-ups caught | self-contained left alone | accuracy |', '|---|---|---|---|']
    labelled = [(r['case']['followup'], (r['run']['signals'] or {}).get('contextual')) for r in rows
                if r['case']['followup'] is not None and r['run']['signals']]
    for t in [0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]:
        pos = [p for y, p in labelled if y]
        neg = [p for y, p in labelled if not y]
        tp = sum(p >= t for p in pos)
        tn = sum(p < t for p in neg)
        mark = ' (current)' if abs(t - float(os.getenv('DECISIONS_CONTEXT_MIN', '0.7'))) < 1e-9 else ''
        lines.append(f'| {t:.1f}{mark} | {tp}/{len(pos)} | {tn}/{len(neg)} | '
                     f'{(tp + tn) / max(1, len(labelled)):.2f} |')
    return lines


def answer_probabilities(search):
    """{FAQ id: probability} the relevance check gave a search: the 'answers' probabilities of the tiered check, or
    the single probability of the old check (files written before 2026-10-10 hold the old shape)."""
    rel = search.get('relevance') or {}
    return rel.get('answers') or {} if isinstance(rel.get('answers'), dict) else rel


def sweep_relevance(rows, threshold):
    """Relevance check at several thresholds, over every candidate it scored (the 'answers it' probability). A
    candidate counts as positive when it is in the case's expected ids (answer / same_or_answer); everything else,
    and every candidate of a no_answer case, is negative. Other FAQs that would also be acceptable count as negative,
    so precision is a lower bound."""
    pairs = []
    for r in rows:
        good = set(r['case']['expect'].get('answer') or r['case']['expect'].get('same_or_answer') or [])
        for s in r['run']['searches']:
            for fid, p in answer_probabilities(s).items():
                pairs.append((fid in good, p))
    lines = ['| DECISIONS_ANSWERS_MIN (old runs: DECISIONS_RELEVANT_MIN) | expected FAQs kept | other FAQs kept | precision |',
             '|---|---|---|---|']
    for t in [0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8]:
        tp = sum(1 for y, p in pairs if y and p >= t)
        fp = sum(1 for y, p in pairs if not y and p >= t)
        pos = sum(1 for y, _ in pairs if y)
        mark = ' (current)' if abs(t - float(os.getenv('DECISIONS_ANSWERS_MIN', '0.5'))) < 1e-9 else ''
        lines.append(f'| {t:.1f}{mark} | {tp}/{pos} | {fp} | {tp / max(1, tp + fp):.2f} |')
    return lines


def metrics_lines(rows):
    """The numbers the phase 1 gate reads (spec 01, 5.5)."""
    v = Counter(r['verdict'] for r in rows)
    kinds = Counter(r['kind'] for r in rows)
    answered_right = sum(1 for r in rows if r['kind'] == 'answered' and r['verdict'] == 'correct')
    latencies = [r['run']['latency'] for r in rows] or [0]
    return ['| metric | runs |', '|---|---|',
            f"| WRONG (an FAQ answered that is not expected) | {v['WRONG']} |",
            f'| answered and correct | {answered_right} |',
            f"| correct, all kinds (answered, right refusal, same FAQ) | {v['correct']} |",
            f"| confirm_right | {v['confirm_right']} |",
            f"| confirm_wrong | {v['confirm_wrong']} |",
            f"| confirm_unneeded | {v['confirm_unneeded']} |",
            f"| related offers | {kinds['related']} |",
            f"| options | {kinds['options']} |",
            f"| missed | {v['missed']} |",
            f'| latency median / max (s) | {statistics.median(latencies):.1f} / {max(latencies):.1f} |']


def regrade(path, cases):
    """Rows from a stored results file, graded again with the current case labels. Calls no model."""
    by_id = {c['id']: c for c in cases}
    rows = []
    for item in json.loads(Path(path).read_text()):
        run = {k: v for k, v in item.items() if k not in ('id', 'repeat', 'verdict', 'outcome', 'ids', 'response')}
        run['result'] = {'response': item.get('response')}
        case, kind, ids = by_id[item['id']], item['outcome'], item['ids']
        rows.append(dict(case=case, run=run, kind=kind, ids=ids, verdict=grade(case, kind, ids), repeat=item['repeat']))
    return rows


def report_lines(rows, intro, sweeps=True):
    """The markdown report. `intro` is the header paragraph(s); the sweeps need live probabilities from a run."""
    verdicts = Counter(r['verdict'] for r in rows)
    by_group = defaultdict(Counter)
    for r in rows:
        by_group[r['case']['group']][r['verdict']] += 1
    wrong = [r for r in rows if r['verdict'] == 'WRONG']
    lines = ['# Help panel follow-up eval', ''] + intro + ['', '## Metrics', ''] + metrics_lines(rows)
    lines += ['', '## Verdicts', '', '| verdict | runs |', '|---|---|']
    lines += [f'| {v} | {n} |' for v, n in verdicts.most_common()]
    lines += ['', '**WRONG = an FAQ was answered that does not answer the question. This is the number to drive to '
                  'zero.**', '', '## By group', '', '| group | ' + ' | '.join(sorted(verdicts)) + ' |',
              '|---|' + '---|' * len(verdicts)]
    for g in sorted(by_group):
        lines.append(f'| {g} | ' + ' | '.join(str(by_group[g][v]) for v in sorted(verdicts)) + ' |')
    if sweeps:
        lines += ['', '## Contextual classifier (DECISIONS_CONTEXT_MIN)', ''] + sweep_context(rows, None)
        lines += ['', '## Relevance check, "answers it" probability', ''] + sweep_relevance(rows, None)
    lines += ['', '## Cases', '', '| case | verdict | outcome | ctx | understood as | searches (query: kept) |',
              '|---|---|---|---|---|---|']
    for r in rows:
        searches = '; '.join(f"{s['query'][:50]}: {','.join(s['kept']) or '-'}" for s in r['run']['searches'])
        ctx = (r['run']['signals'] or {}).get('contextual')
        lines.append(f"| {r['case']['id']} | {r['verdict']} | {r['kind']} {','.join(r['ids'])} | "
                     f"{ctx if ctx is not None else '-'} | {(r['run']['searched_for'] or '-').replace('|', '/')} | "
                     f"{searches.replace('|', '/')} |")
    if wrong:
        lines += ['', '## Wrong answers', '']
        lines += [f"- {r['case']['id']}: \"{r['case']['message']}\" answered with {r['ids'][0]}; expected "
                  f"{r['case']['expect']}" for r in wrong]
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--regrade', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    cases = json.loads(CASES.read_text(encoding='utf-8'))['queries']
    rows = regrade(args.regrade, cases)
    intro = [f"{len(rows)} recorded runs regraded with the labels in `{CASES.name}`."]
    args.report.write_text('\n'.join(report_lines(rows, intro, sweeps=False)) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
