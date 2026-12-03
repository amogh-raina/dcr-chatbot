"""Release identity from validated local artifacts; no credentials or user text."""
import hashlib
import os
from pathlib import Path
import re

from dcrai import registry


def knowledge_identity(bundle):
    from faq_search.contract import catalogue_version, content_version
    from faq_search.knowledge_release import validate
    records, metadata, _vectors = validate(bundle)
    commit = os.environ.get('APP_RELEASE_COMMIT', 'local')
    if commit != 'local' and not re.fullmatch(r'[a-f0-9]{40}', commit):
        raise ValueError('APP_RELEASE_COMMIT must be a full commit SHA')
    return {
        'release_version': registry.get('DEMO_VERSION'),
        'commit': commit,
        'catalogue_version': catalogue_version({row['id']: row for row in records['records']}),
        'index_version': content_version(metadata),
        'bundle_manifest_sha256': hashlib.sha256((Path(bundle) / 'manifest.json').read_bytes()).hexdigest(),
    }
