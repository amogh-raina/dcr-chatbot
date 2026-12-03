"""Provenance observed by the evaluator, not evidence about a separately running app.

This helper never loads dotenv, reads runtime traces, captures environment variables wholesale,
prints git diffs, or stores secrets. The tracked-diff digest excludes untracked files.
"""
import hashlib
from pathlib import Path
import subprocess

from dcrai import registry

ROOT = Path(__file__).resolve().parents[2]
FILES = {
    'faq_records': 'faq_search/data/faq_qa_records.json',
    'faq_embedding_metadata': 'faq_search/data/faq_embeddings_meta.json',
    'faq_vectors': 'faq_search/data/faq_embeddings.npy',
    'graph_source': 'xml graphs/SU_handicaptillaeg_FAQ_Retrieval_Clean_NoEffect.xml',
    'live_driver': 'evals/support/phase2_live.py',
    'observation_reporter': 'evals/support/phase2_observations.py',
    'provenance_helper': 'evals/support/phase2_provenance.py',
}


def _digest(path):
    try:
        with Path(path).open('rb') as f:
            h = hashlib.sha256()
            for chunk in iter(lambda: f.read(1024 * 1024), b''):
                h.update(chunk)
            return h.hexdigest()
    except OSError:
        return None


def _git(root, *args):
    try:
        return subprocess.run(['git', '-C', str(root), *args], capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None


def collect_local(root=ROOT):
    """Return local evaluator provenance. None means unavailable, never an inferred app value.

    'tracked_diff_sha256' includes staged and unstaged tracked changes against HEAD; it does
    not include untracked files. Explicit content hashes cover the listed local source files.
    The local registry snapshot reflects the evaluator process, not a separate app process.
    """
    root = Path(root)
    rev = _git(root, 'rev-parse', 'HEAD')
    diff = _git(root, 'diff', '--binary', 'HEAD', '--')
    untracked = _git(root, 'ls-files', '--others', '--exclude-standard', '-z')
    try:
        snap = registry.snapshot()
        settings = snap['settings']
        local_config = {
            'registry_version': snap['version'],
            'prompt_version': snap['prompts_version'],
            'models': {k: settings[k] for k in ('DECISIONS_MODEL', 'FAQ_MATCH_MODEL') if k in settings},
            'thresholds': {k: registry.get(k) for k, value in registry.SETTINGS.items()
                           if value.cls == 'threshold'},
            'outcome_mode': settings.get('OUTCOME_MODE'),
        }
    except (KeyError, OSError, TypeError, ValueError):
        local_config = None
    return {
        'scope': 'evaluator process and local checkout; running app values are not verified',
        'code_revision': rev.decode('ascii').strip() if rev is not None else None,
        'tracked_diff_sha256': hashlib.sha256(diff).hexdigest() if diff is not None else None,
        'untracked_present': bool(untracked) if untracked is not None else None,
        'local_files_sha256': {name: _digest(root / path) for name, path in FILES.items()},
        'observer_config': local_config,
    }
