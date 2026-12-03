"""Driver mechanics only: no model, network, dotenv or weights."""
import json
from pathlib import Path
import tempfile
import unittest

from evals.runners.openrouter_regression_live import plan_jobs, run, trace_metadata


class RegressionDriverTests(unittest.TestCase):
    def test_operational_circuit_breaker_stops_unattempted_paid_work(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'cases.json'
            source.write_text(json.dumps({'cases': [
                {'id': f'case-{n}', 'split': 'dev', 'surface': 'faq',
                 'turns': [{'message': 'Fictional question?'}]} for n in range(6)]}))
            called = []
            def failed(case, *args):
                called.append(case['id'])
                return {'case_id': case['id'], 'sequence_status': 'inconclusive',
                        'operational_failures': [{'status': 'unavailable'}]}
            data = run([source], 'dev', '1', 'http://local', root / 'capture.json',
                       workers=1, runner=failed)
            self.assertEqual(len(called), 3)
            self.assertEqual(data['metadata']['run_status'], 'operational_failure_checkpoint')
            self.assertIsNone(data['summary']['reported_cost'])

    def fixture(self, root):
        source = root / 'cases.json'
        source.write_text(json.dumps({'cases': [
            {'id': 'dev', 'split': 'dev', 'surface': 'faq', 'execution': 'independent_turns',
             'turns': [{'message': 'One?'}, {'message': 'Two?'}]},
            {'id': 'sealed', 'split': 'heldout', 'surface': 'faq', 'turns': [{'message': 'Sealed'}]}]}))
        return source

    def test_split_expansion_preserves_all_variants_and_resume_does_not_replay(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = self.fixture(root)
            jobs, _, count = plan_jobs([source], 'dev')
            self.assertEqual((count, len(jobs)), (1, 2))
            called = []
            def runner(case, graph, base, timeout):
                called.append(case['id'])
                return {'case_id': case['id'], 'source_case_id': case['source_case_id'],
                        'sequence_status': 'complete', 'turns': [{}]}
            output = root / 'run.json'
            run([source], 'dev', '1', 'http://local', output, workers=1, limit=1, runner=runner)
            data = run([source], 'dev', '1', 'http://local', output, workers=1, resume=True, runner=runner)
            self.assertEqual(len(set(called)), 2)
            self.assertEqual(data['metadata']['run_status'], 'complete')
            self.assertEqual(data['summary']['attempted_case_units'], 1)
            source.write_text(source.read_text() + ' ')
            with self.assertRaises(ValueError):
                run([source], 'dev', '1', 'http://local', output, resume=True, runner=runner)

    def test_stop_file_prevents_queued_jobs_and_trace_metadata_drops_inputs(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = self.fixture(root)
            stop = root / 'stop'
            stop.touch()
            data = run([source], 'dev', '1', 'http://local', root / 'run.json',
                       stop_file=stop, runner=lambda *args: self.fail('must stop before request'))
            self.assertEqual(data['observations'], [])
            interaction = 'a' * 32
            (root / (interaction + '.jsonl')).write_text(json.dumps({
                'interaction_id': interaction, 'kind': 'turn', 'turn': 1, 'calls': [
                    {'api': 'openrouter_decisions', 'actual_model': 'luna', 'provider': 'OpenAI',
                     'input': 'never exported', 'output': 'never exported', 'usage': {'cost': 0.01}}]}) + '\n')
            result = trace_metadata({'runtime_metadata': {'interaction_id': interaction}}, root)
            self.assertEqual(result['calls'][0]['usage'], {'cost': 0.01})
            self.assertNotIn('input', result['calls'][0])
            self.assertNotIn('output', result['calls'][0])
