import json
from pathlib import Path
import tempfile
import unittest

from evals.support.conversation_modes_paired import adapt_case, expand_case, run, schedule, validate_modes


class ConversationModesPairedTests(unittest.TestCase):
    def test_schedule_balances_all_six_orders(self):
        rows = list(schedule(['case'], 6))
        self.assertEqual(len(rows), 18)
        for position in (1, 2, 3):
            self.assertEqual({m: sum(1 for _, _, mode, p in rows if mode == m and p == position)
                              for m in ('normal', 'turn_context_v1', 'conversation_v2')},
                             {'normal': 2, 'turn_context_v1': 2, 'conversation_v2': 2})

    def test_reject_same_url_and_nonlocal_url(self):
        with self.assertRaises(ValueError):
            validate_modes({'normal': 'http://127.0.0.1:8080',
                            'turn_context_v1': 'http://127.0.0.1:8080/',
                            'conversation_v2': 'http://127.0.0.1:8082'})
        with self.assertRaises(ValueError):
            validate_modes({'normal': 'https://example.org', 'turn_context_v1': 'http://localhost:1',
                            'conversation_v2': 'http://localhost:2'})

    def test_staged_cases_convert_without_promoting_labels(self):
        adapted = adapt_case({'id': 'x', 'surface': 'faq', 'turns': [
            {'message': '?', 'expect': {'no_answer': True}}, {'message': 'Why?'}]})
        self.assertEqual(adapted['surface'], 'general_faq')
        self.assertEqual(adapted['steps'], [{'message': '?'}, {'message': 'Why?'}])
        self.assertNotIn('expect', str(adapted))
        with self.assertRaises(ValueError):
            adapt_case({'id': 'x', 'surface': 'help', 'field': 'documentation',
                        'turns': [{'message': 'Why?'}]})

    def test_independent_translations_and_chains_are_separate_sessions(self):
        case = {'id': 'x', 'surface': 'faq', 'execution': 'independent_turns',
                'turns': [{'message': 'Why?'}, {'message': 'Hvorfor?'}]}
        variants = expand_case(case)
        self.assertEqual([v['turns'] for v in variants], [[{'message': 'Why?'}], [{'message': 'Hvorfor?'}]])
        case.update(execution='alternatives', alternatives=[{'turns': [{'message': 'A'}, {'message': 'B'}]},
                                                           {'turns': [{'message': 'C'}, {'message': 'D'}]}])
        self.assertEqual([v['turns'][0]['message'] for v in expand_case(case)], ['A', 'C'])
        case.pop('execution')
        with self.assertRaises(ValueError):
            expand_case(case)

    def test_capture_keeps_modes_and_failed_setup_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            case_file = Path(directory, 'cases.json')
            case_file.write_text('{}', encoding='utf-8')
            output = Path(directory, 'observed.json')
            case = {'id': 'x', 'surface': 'general_faq', 'message': 'Hello?'}
            modes = dict(zip(('normal', 'turn_context_v1', 'conversation_v2'),
                             ('http://localhost:1001', 'http://localhost:1002', 'http://localhost:1003')))

            def fake(case, graph, base, factory, timeout):
                return {'case_id': case['id'], 'surface': case['surface'], 'setup_status': 'inconclusive',
                        'sequence_status': 'not_started', 'steps': []}

            result = run({'x': case}, ['x'], '123', modes, 1, 10, output, case_file, fake)
            self.assertEqual(len(result['observations']), 3)
            self.assertTrue(all(r['setup_status'] == 'inconclusive' for r in result['observations']))
            self.assertIn('not independently verified', result['metadata']['mode_configuration'])
            self.assertEqual(json.loads(output.read_text())['metadata']['run_status'], 'complete')
            with self.assertRaises(FileExistsError):
                run({'x': case}, ['x'], '123', modes, 1, 10, output, case_file, fake)


if __name__ == '__main__':
    unittest.main()
