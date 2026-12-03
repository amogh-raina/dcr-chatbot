"""Offline structural audit; does not run models or inspect private traces."""
import collections
import json
from pathlib import Path


def main():
    root = Path(__file__).resolve().parent
    catalogue = json.loads((root.parents[2] / 'faq_search/data/faq_qa_records.json').read_text())
    known = {record['id'] for record in catalogue['records']}
    families = collections.defaultdict(set)
    ids = set()
    for name, expected in [('standalone', 220), ('multiturn', 120), ('negative_edge', 80)]:
        document = json.loads((root / (name + '.json')).read_text())
        cases = document['cases']
        assert len(cases) == expected, name
        for case in cases:
            assert case['id'] not in ids, case['id']
            ids.add(case['id'])
            assert case['label_status'] == 'provisional'
            assert case['review_status'] == 'unreviewed'
            families[case['family_id']].add(case['split'])
            assert case['execution'] in {'sequential', 'independent_turns', 'alternatives'}
            if case['surface'] == 'help':
                assert case['field'] == case['setup']['target_field'] == 'Form0:Email'
            alternatives = case.get('alternatives', [])
            if case['execution'] == 'alternatives':
                assert len(alternatives) == 2
                assert all(len(a['turns']) == 2 for a in alternatives)
            all_turns = case['turns'] + [t for a in alternatives for t in a['turns']]
            for turn in all_turns:
                assert turn['message'].strip()
                assert turn['outcome'] in {'answer', 'clarify', 'unsupported', 'out_of_scope', 'non_question'}
                assert set(turn['expect'].get('answer', [])) <= known
                assert bool(turn['expect'].get('answer')) != bool(turn['expect'].get('no_answer'))
                assert turn['constraints']
        print(name, len(cases), dict(collections.Counter(case['split'] for case in cases)))
    assert all(len(splits) == 1 for splits in families.values()), 'Family split leakage'
    print(f'PASS: {len(ids)} cases; {len(families)} families; no family crosses partitions.')


if __name__ == '__main__':
    main()
