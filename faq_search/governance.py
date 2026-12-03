"""Validate the review inventory and index offline without altering runtime serving.

An engineering status is not an approval. A matching fingerprint is not proof that
an answer is legally correct. See docs/reviews/FAQ_GOVERNANCE.md.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
import hashlib
import json
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'faq_search' / 'data'
REGISTER = ROOT / 'faq_search' / 'review_register.json'
COVERAGE = ROOT / 'docs' / 'reviews' / 'faq_needs_coverage.json'
FINGERPRINT_FIELDS = ('id', 'canonical_question', 'question_variants', 'answer_text', 'citation',
                      'topic', 'status', 'availability')
REVIEW_STATES = {'unreviewed', 'candidate', 'evidence_linked', 'drafted', 'under_review', 'approved', 'retired'}
COVERAGE_STATES = {'full', 'partial', 'absent', 'uncertain'}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def fingerprint(record):
    selected = {k: record.get(k) for k in FINGERPRINT_FIELDS}
    return hashlib.sha256(json.dumps(selected, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode('utf-8')).hexdigest()


def _unique_ids(items, name, errors):
    if not isinstance(items, list) or any(not isinstance(x, dict) or not isinstance(x.get('id'), str)
                                          or not x['id'] for x in items):
        errors.append(f'{name}: expected a list of entries with non-empty string IDs')
        return {}
    out = {x['id']: x for x in items}
    if len(out) != len(items):
        errors.append(f'{name}: duplicate ID')
    return out


def _nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def _date(value):
    if not _nonempty(value):
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


def _locator(value, root):
    """Only validate locator shape/local existence, not authority, legal meaning or freshness."""
    if not _nonempty(value):
        return False
    if value.startswith('https://'):
        u = urlparse(value)
        return bool(u.hostname) and not u.username and not u.password
    path = (root / value.split('#', 1)[0]).resolve()
    return path.is_relative_to(root.resolve()) and path.is_file()


def validate(records, metadata, vectors, register, coverage, root=ROOT, paths=None):
    """Return errors; never contact a service or mutate the provided objects."""
    import numpy as np

    root = Path(root)
    errors = []
    if not all(isinstance(x, dict) for x in (records, metadata, register, coverage)):
        return ['top-level JSON values must be objects']
    if register.get('schema_version') != 1 or coverage.get('schema_version') != 1:
        errors.append('unsupported governance schema version')
    by_id = _unique_ids(records.get('records'), 'catalogue', errors)
    entries = _unique_ids(register.get('entries'), 'review register', errors)
    needs = _unique_ids(coverage.get('needs'), 'coverage', errors)
    if set(by_id) != set(entries):
        errors.append('review register IDs must match catalogue IDs exactly')
    if register.get('catalogue_schema_version') != records.get('schema_version'):
        errors.append('review register catalogue schema version mismatch')
    for rid in set(by_id) & set(entries):
        record, entry = by_id[rid], entries[rid]
        if entry.get('catalogue_fingerprint') != fingerprint(record):
            errors.append(f'{rid}: catalogue content changed since inventory')
        if entry.get('catalogue_status') != record.get('status'):
            errors.append(f'{rid}: catalogue status mismatch')
        if entry.get('source_citation_as_recorded') != (record.get('citation') or None):
            errors.append(f'{rid}: recorded source citation mismatch')
        review = entry.get('review')
        if not isinstance(review, dict) or review.get('state') not in REVIEW_STATES:
            errors.append(f'{rid}: invalid review state')
            continue
        for field in ('review_date', 'next_review_date'):
            if review.get(field) is not None and not _date(review[field]):
                errors.append(f'{rid}: {field} must be an ISO date or null')
        if review['state'] == 'approved':
            if not all(_nonempty(v) for v in (entry.get('owner'), review.get('reviewer'),
                       entry.get('source_version_or_effective_date'), entry.get('applicability_and_exclusions'))):
                errors.append(f'{rid}: approval needs owner, reviewer, source version and applicability')
            if not _date(review.get('review_date')):
                errors.append(f'{rid}: approval needs a review date')
            if not _locator(entry.get('source_locator_verified'), root) or not _locator(review.get('evidence'), root):
                errors.append(f'{rid}: approval needs valid source and review evidence locators')
    for nid, need in needs.items():
        if not _nonempty(need.get('need')) or not _nonempty(need.get('research_locator')):
            errors.append(f'{nid}: need and research locator are required')
        ids = need.get('candidate_faq_ids')
        if not isinstance(ids, list) or any(not isinstance(i, str) or i not in by_id for i in ids):
            errors.append(f'{nid}: invalid candidate FAQ IDs')
        if need.get('coverage') not in COVERAGE_STATES or need.get('review_status') not in REVIEW_STATES:
            errors.append(f'{nid}: invalid coverage or review status')
        if not _locator(need.get('source_candidate'), root):
            errors.append(f'{nid}: invalid candidate source locator')
        if need.get('source_kind') not in {'guideline_snapshot', 'official_webpage_snapshot', 'internal_faq_draft'}:
            errors.append(f'{nid}: invalid candidate source kind')
        if not isinstance(need.get('official_authority_and_currency_verified'), bool):
            errors.append(f'{nid}: source verification must be true or false')
        elif need['official_authority_and_currency_verified'] and (
                need.get('source_kind') == 'internal_faq_draft' or not _nonempty(need.get('owner'))
                or not _nonempty(need.get('source_version_or_effective_date'))):
            errors.append(f'{nid}: verified sources need an official source candidate, owner and version/date')
        for name in ('application_event_ids', 'candidate_variants_unpublished'):
            value = need.get(name)
            if not isinstance(value, list) or any(not _nonempty(x) for x in value):
                errors.append(f'{nid}: {name} must be a list of non-empty strings')
        if need.get('review_status') == 'approved':
            errors.append(f'{nid}: needs are evidence mappings, not answer approvals')
    rows = metadata.get('rows')
    if not isinstance(rows, list):
        errors.append('embedding metadata rows must be a list')
        rows = []
    if metadata.get('source_schema_version') != records.get('schema_version'):
        errors.append('embedding source schema mismatch')
    if metadata.get('num_rows') != len(rows) or not _nonempty(metadata.get('model')):
        errors.append('embedding row count or model is invalid')
    if metadata.get('num_records_total') != len(by_id) or metadata.get('num_records_covered') != len(
            {r.get('id') for r in rows if isinstance(r, dict)}):
        errors.append('embedding record coverage count mismatch')
    represented = set()
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or row.get('id') not in by_id or row.get('row') != index:
            errors.append(f'embedding row {index}: invalid row or ID')
            continue
        rec = by_id[row['id']]
        kind, variant = row.get('kind'), row.get('variant_index')
        if kind == 'canonical' and variant is None:
            text = rec.get('canonical_question')
            key = (row['id'], kind, None)
        elif kind == 'variant' and isinstance(variant, int) and not isinstance(variant, bool) \
                and 0 <= variant < len(rec.get('question_variants', [])):
            text = rec['question_variants'][variant]
            key = (row['id'], kind, variant)
        else:
            errors.append(f'embedding row {index}: invalid kind or variant index')
            continue
        if key in represented or row.get('text') != str(text or '').strip() or row.get('status') != rec.get('status'):
            errors.append(f'embedding row {index}: duplicate, text or status mismatch')
        represented.add(key)
    if metadata.get('skip_unanswered') not in (True, False):
        errors.append('embedding skip_unanswered must be a boolean')
    included = {rid: rec for rid, rec in by_id.items()
                if not (metadata.get('skip_unanswered') is True and rec.get('status') == 'gap_stub')}
    expected = {(rid, 'canonical', None) for rid, rec in included.items()
                if str(rec.get('canonical_question') or '').strip()}
    expected |= {(rid, 'variant', i) for rid, rec in by_id.items()
                 if rid in included for i, value in enumerate(rec.get('question_variants', []))
                 if str(value or '').strip()}
    if represented != expected:
        errors.append('embedding rows do not cover exactly the catalogue questions and variants')
    if not isinstance(vectors, np.ndarray) or vectors.ndim != 2 or vectors.shape != (len(rows), metadata.get('dim')):
        errors.append('embedding vector shape does not match metadata')
    elif not np.isfinite(vectors).all():
        errors.append('embedding vectors contain non-finite values')
    elif metadata.get('normalized') is not True or not np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=0.01):
        errors.append('embedding vectors do not match the normalized metadata')
    if paths:
        snapshot = register.get('index_snapshot') or {}
        for name in ('records', 'vectors', 'metadata'):
            if snapshot.get(name) != digest(paths[name]):
                errors.append(f'{name}: index snapshot hash mismatch')
    return errors


def main():
    import numpy as np

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--records', type=Path, default=DATA / 'faq_qa_records.json')
    parser.add_argument('--metadata', type=Path, default=DATA / 'faq_embeddings_meta.json')
    parser.add_argument('--vectors', type=Path, default=DATA / 'faq_embeddings.npy')
    parser.add_argument('--register', type=Path, default=REGISTER)
    parser.add_argument('--coverage', type=Path, default=COVERAGE)
    args = parser.parse_args()
    try:
        paths = {'records': args.records, 'metadata': args.metadata, 'vectors': args.vectors}
        records = json.loads(args.records.read_text(encoding='utf-8'))
        metadata = json.loads(args.metadata.read_text(encoding='utf-8'))
        register = json.loads(args.register.read_text(encoding='utf-8'))
        coverage = json.loads(args.coverage.read_text(encoding='utf-8'))
        vectors = np.load(args.vectors, allow_pickle=False)
        errors = validate(records, metadata, vectors, register, coverage, paths=paths)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f'Cannot validate governance files: {type(error).__name__}: {error}')
        return 1
    if errors:
        for error in errors:
            print(f'ERROR: {error}')
        return 1
    print(f"OK: {len(records['records'])} catalogue records, {len(coverage['needs'])} needs, "
          f"{len(metadata['rows'])} vector rows; this is not content approval")
    counts = Counter(entry['review']['state'] for entry in register['entries'])
    print('Review inventory: ' + ', '.join(f'{state}={count}' for state, count in sorted(counts.items())))
    print('This tool does not change which records the demo serves.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
