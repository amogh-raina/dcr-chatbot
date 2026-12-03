"""Build synthetic vectors for offline image checks; never publish this bundle."""
import argparse
import json
from pathlib import Path
import tempfile

import numpy as np

from faq_search.embeddings import CONFIG
from faq_search.knowledge_release import build


class FixtureEncoder:
    def encode(self, texts):
        vectors = np.zeros((len(texts), CONFIG['dimensions']), dtype=np.float32)
        vectors[:, 0] = 1
        return vectors


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as temporary:
        source = Path(temporary) / 'records.json'
        source.write_text(json.dumps({'schema_version': 1, 'records': [{
            'id': 'CI_ONLY', 'canonical_question': 'Synthetic build check?',
            'question_variants': [], 'answer_text': 'Synthetic fixture; not a real FAQ answer.',
        }]}))
        build(source, args.output, encoder=FixtureEncoder())
    print('Synthetic build-only bundle created; never use it for a demo or release.')


if __name__ == '__main__':
    main()
