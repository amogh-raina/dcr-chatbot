"""Versioned compact retrieval transport; candidates are not answerability decisions.

Both processes hash their loaded catalogue, including questions and variants. A compact
ID can only be expanded when it refers to that exact catalogue snapshot.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

from dcrai import paths

CONTRACT_VERSION = 'faq-candidates-v1'
CANDIDATE_COUNTS = (3, 5, 10, 20, 55)
DEFAULT_CANDIDATE_COUNT = 10
COSINE_ROUNDING_TOLERANCE = 0.005


class ContractError(ValueError):
    """An unavailable/incompatible retrieval result, never evidence of no coverage."""

    def __init__(self, message, *, code='contract_invalid', score=None):
        super().__init__(message)
        self.code = code if code in ('unknown_candidate', 'nonfinite_score', 'score_out_of_range') else 'contract_invalid'
        self.score = score if type(score) in (int, float) else None


TRANSPORT_PREFIX = '[faq-candidates-v1:'
TRANSPORT_PATTERN = re.compile(r'^\[faq-candidates-v1:(3|5|10|20|55)\] (.+)$', re.S)


def encode_query(query, candidate_count=DEFAULT_CANDIDATE_COUNT):
    if (candidate_count not in CANDIDATE_COUNTS or type(candidate_count) is not int
            or not isinstance(query, str) or not query.strip()):
        raise ContractError('Invalid experimental query')
    query = query.strip()
    if len(query) > 500 or query.startswith(TRANSPORT_PREFIX):
        raise ContractError('Invalid experimental query')
    return f'{TRANSPORT_PREFIX}{candidate_count}] {query}'


def decode_query(query):
    """Recognize explicit versioned transport; ordinary baseline questions return None."""
    if not isinstance(query, str) or not query.startswith(TRANSPORT_PREFIX):
        return None
    match = TRANSPORT_PATTERN.fullmatch(query)
    if not match or len(match[2].strip()) > 500 or not match[2].strip():
        raise ContractError('Invalid experimental query')
    if match[2].strip().startswith(TRANSPORT_PREFIX):
        raise ContractError('Nested experimental query')
    return match[2].strip(), int(match[1])


def content_version(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                         allow_nan=False).encode('utf-8')
    return 'sha256:' + hashlib.sha256(encoded).hexdigest()


def catalogue_version(records):
    """Hash the actual loaded records, independent of JSON formatting and record order."""
    return content_version([records[key] for key in sorted(records)])


def load_catalogue(records_path=None):
    source = Path(records_path) if records_path is not None else paths.FAQ_DATA / 'faq_qa_records.json'
    try:
        data = json.loads(source.read_text(encoding='utf-8'))
        records = {}
        for record in data['records']:
            identifier = record['id']
            if not isinstance(identifier, str) or not identifier or identifier in records:
                raise ContractError('Invalid catalogue identifier')
            records[identifier] = record
        return catalogue_version(records), records
    except (OSError, ValueError, TypeError, KeyError) as error:
        raise ContractError('Catalogue unavailable') from error


def build_candidates(results, records, index_metadata, candidate_count=DEFAULT_CANDIDATE_COUNT):
    if type(candidate_count) is not int or candidate_count not in CANDIDATE_COUNTS:
        raise ContractError('Unsupported candidate count')
    candidates, seen = [], set()
    for result in results:
        identifier, score = result.id, float(result.score)
        if identifier not in records:
            raise ContractError('Unknown retrieval candidate', code='unknown_candidate')
        if not math.isfinite(score):
            raise ContractError('Nonfinite retrieval score', code='nonfinite_score', score=score)
        if not -1 - COSINE_ROUNDING_TOLERANCE <= score <= 1 + COSINE_ROUNDING_TOLERANCE:
            raise ContractError('Retrieval score outside cosine range', code='score_out_of_range', score=score)
        # The live MPS encoder/index returned 1.0017285 for a canonical match.
        # Permit at most 0.5% normalization drift at the service boundary only.
        # Candidate order is unchanged; wire/host scores remain in [-1, 1].
        score = max(-1.0, min(1.0, score))
        if identifier not in seen:
            candidates.append({'id': identifier, 'score': round(score, 4)})
            seen.add(identifier)
        if len(candidates) == candidate_count:
            break
    return {'contract_version': CONTRACT_VERSION, 'catalogue_version': catalogue_version(records),
            'index_version': content_version(index_metadata), 'candidate_count': candidate_count,
            'candidates': candidates}


def hydrate_candidates(payload, records_path=None, index_metadata_path=None):
    """Load full mapped answers only after checking the service catalogue version.

    Raises ContractError for missing records or version mismatches. Callers must show
    unavailable instead of converting these failures into a no-answer outcome.
    """
    version, records = load_catalogue(records_path)
    if not isinstance(payload, dict) or payload.get('contract_version') != CONTRACT_VERSION:
        raise ContractError('Unsupported retrieval contract')
    if payload.get('catalogue_version') != version:
        raise ContractError('Retrieval catalogue version mismatch')
    metadata_path = (Path(index_metadata_path) if index_metadata_path is not None
                     else paths.FAQ_DATA / 'faq_embeddings_meta.json')
    try:
        expected_index = content_version(json.loads(metadata_path.read_text(encoding='utf-8')))
    except (OSError, ValueError, TypeError) as error:
        raise ContractError('Index metadata unavailable') from error
    if payload.get('index_version') != expected_index:
        raise ContractError('Retrieval index version mismatch')
    count = payload.get('candidate_count')
    rows = payload.get('candidates')
    if type(count) is not int or count not in CANDIDATE_COUNTS or not isinstance(rows, list) or len(rows) > count:
        raise ContractError('Invalid retrieval candidate count')
    found, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            raise ContractError('Invalid retrieval candidate')
        identifier, score = row.get('id'), row.get('score')
        if (not isinstance(identifier, str) or identifier not in records or identifier in seen
                or type(score) not in (int, float) or not math.isfinite(score) or not -1 <= score <= 1):
            raise ContractError('Invalid retrieval candidate')
        record = records[identifier]
        if any(not isinstance(record.get(key), str) or not record[key].strip()
               for key in ('canonical_question', 'answer_text', 'citation')):
            raise ContractError('Incomplete mapped FAQ record')
        seen.add(identifier)
        found.append({'id': identifier, 'question': record['canonical_question'],
                      'answer': record['answer_text'], 'citation': record['citation'], 'score': score})
    return found
