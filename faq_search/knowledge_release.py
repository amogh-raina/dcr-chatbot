"""Build, validate and export immutable FAQ knowledge bundles."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

import numpy as np

from faq_search.embed_faq_data import collect_texts
from faq_search.embeddings import CONFIG, HostedEncoder, fingerprint, normalize

FILES = ('faq_qa_records.json', 'faq_embeddings.npy', 'faq_embeddings_meta.json', 'questions_answers.txt')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def validate(path, allow_other_config=False):
    path = Path(path)
    manifest = json.loads((path / 'manifest.json').read_text(encoding='utf-8'))
    if manifest.get('version') != 1 or set(manifest.get('files', {})) != set(FILES):
        raise ValueError('Invalid bundle manifest')
    if any(digest(path / name) != manifest['files'][name] for name in FILES):
        raise ValueError('Bundle checksum mismatch')
    records = json.loads((path / FILES[0]).read_text(encoding='utf-8'))
    meta = json.loads((path / FILES[2]).read_text(encoding='utf-8'))
    config = meta['embedding_config']
    if (not allow_other_config and config != CONFIG) or meta.get('config_fingerprint') != fingerprint(config):
        raise ValueError('Unsupported embedding configuration')
    ids = [r['id'] for r in records['records']]
    if len(ids) != len(set(ids)) or not ids:
        raise ValueError('Invalid record IDs')
    rows = collect_texts(records['records'], False)
    for i, row in enumerate(rows):
        row['row'] = i
    if not rows or rows != meta.get('rows') or meta.get('num_rows') != len(rows):
        raise ValueError('Embedding rows do not match catalogue')
    if meta.get('dim') != config['dimensions'] or meta.get('model') != config['model'] or meta.get('normalized') is not True:
        raise ValueError('Invalid embedding metadata')
    vectors = np.load(path / FILES[1], allow_pickle=False)
    normalized = normalize(vectors, len(rows), config['dimensions'])
    if not np.allclose(vectors, normalized, rtol=1e-5, atol=1e-6):
        raise ValueError('Embedding vectors are not normalized')
    return records, meta, vectors


def build(records_path, output, previous=None, encoder=None, batch_size=32):
    output = Path(output)
    if output.exists():
        raise FileExistsError('Bundle destination already exists')
    if batch_size < 1:
        raise ValueError('Batch size must be positive')
    data = json.loads(Path(records_path).read_text(encoding='utf-8'))
    records = data['records']
    ids = [r['id'] for r in records]
    if not ids or len(ids) != len(set(ids)):
        raise ValueError('Invalid record IDs')
    rows = collect_texts(records, False)
    if not rows:
        raise ValueError('No question texts')
    cached = {}
    if previous:
        _, old_meta, old_vectors = validate(previous, allow_other_config=True)
        if old_meta['config_fingerprint'] == fingerprint():
            cached = {row['text']: old_vectors[i] for i, row in enumerate(old_meta['rows'])}
    missing = list(dict.fromkeys(row['text'] for row in rows if row['text'] not in cached))
    if missing:
        encoder = encoder or HostedEncoder()
        for start in range(0, len(missing), batch_size):
            batch = missing[start:start + batch_size]
            vectors = normalize(encoder.encode(batch), len(batch), CONFIG['dimensions'])
            cached.update(zip(batch, vectors))
    matrix = np.stack([cached[row['text']] for row in rows]).astype(np.float32)
    for i, row in enumerate(rows):
        row['row'] = i
    meta = {'model': CONFIG['model'], 'dim': CONFIG['dimensions'], 'normalized': True,
            'similarity': 'dot_product', 'num_rows': len(rows),
            'num_records_covered': len({r['id'] for r in rows}), 'num_records_total': len(records),
            'skip_unanswered': False, 'source_schema_version': data.get('schema_version'),
            'embedding_config': CONFIG, 'config_fingerprint': fingerprint(), 'rows': rows}
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix='.knowledge-') as temporary:
        temp = Path(temporary)
        write_json(temp / FILES[0], data)
        np.save(temp / FILES[1], matrix)
        write_json(temp / FILES[2], meta)
        (temp / FILES[3]).write_text('\n\n'.join(
            f"{r['id']}\nQ: {r.get('canonical_question', '')}\nA: {r.get('answer_text', '')}\nSource: {r.get('citation', '')}"
            for r in records) + '\n', encoding='utf-8')
        write_json(temp / 'manifest.json', {'version': 1, 'files': {name: digest(temp / name) for name in FILES}})
        validate(temp)
        # This bundle contains reviewed FAQ content, never credentials or user input.
        # Non-root runtime containers must be able to read the immutable bind mount.
        for member in temp.iterdir():
            member.chmod(0o644)
        temp.chmod(0o755)
        os.rename(temp, output)
    return len(missing)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='command', required=True)
    b = subs.add_parser('build')
    b.add_argument('--records', required=True, type=Path)
    b.add_argument('--output', required=True, type=Path)
    b.add_argument('--previous', type=Path)
    b.add_argument('--batch-size', type=int, default=32)
    v = subs.add_parser('validate')
    v.add_argument('bundle', type=Path)
    e = subs.add_parser('export')
    e.add_argument('bundle', type=Path)
    e.add_argument('destination', type=Path)
    args = parser.parse_args(argv)
    if args.command == 'build':
        from dotenv import load_dotenv
        load_dotenv()
        print(f'Embedded {build(args.records, args.output, args.previous, batch_size=args.batch_size)} unique texts')
    elif args.command == 'validate':
        validate(args.bundle)
        print('Bundle valid')
    else:
        validate(args.bundle)
        shutil.copytree(args.bundle, args.destination)
        validate(args.destination)
        print('Bundle exported')


if __name__ == '__main__':
    main()
