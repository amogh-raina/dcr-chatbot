"""Loaded-code provenance; hashes source files without loading private settings."""
import hashlib
import json
from datetime import datetime, timezone

from dcrai import paths, registry


def source_digest():
    files = [paths.ROOT / 'app.py', paths.ROOT / 'requirements.txt']
    files.extend(path for path in (paths.ROOT / 'requirements-runtime.lock',
                                  paths.ROOT / 'config' / 'release.json') if path.exists())
    files.extend((paths.ROOT / 'dcrai').rglob('*.py'))
    files.extend((paths.ROOT / 'faq_search').rglob('*.py'))
    hashes = {str(path.relative_to(paths.ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
              for path in sorted(files)}
    return hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()


def loaded_snapshot():
    return {'release_version': registry.get('DEMO_VERSION'),
            'runtime_started_at_utc': datetime.now(timezone.utc).isoformat(),
            'runtime_source_sha256': source_digest(),
            'loaded_registry_version': registry.version(),
            'loaded_prompts_version': registry.snapshot()['prompts_version']}
