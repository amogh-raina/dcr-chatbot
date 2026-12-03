import unittest
from unittest.mock import patch
from xml.etree.ElementTree import Element

from app import create_app


class PilotWebTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({'graph_id': '42', 'api_key': 'secret', 'token': 'secret',
                               'root_url': 'https://repository.example/'})
        self.client = self.app.test_client()
        self.headers = {'X-Session-ID': 'test-session'}

    def test_config_and_closed_legacy_routes(self):
        result = self.client.get('/api/config').get_json()
        self.assertEqual(result['default_graph_id'], '42')
        self.assertNotIn('secret', str(result))
        self.assertEqual(self.client.get('/api/parsed-graph/42').status_code, 404)
        self.assertEqual(self.client.get('/').status_code, 302)

    def test_request_boundary_before_network_calls(self):
        with patch('dcrai.web.app.repo.get_graph') as get_graph:
            self.assertEqual(self.client.post('/init', json={'graph_id': '43'}, headers=self.headers).status_code, 403)
            self.assertEqual(self.client.post('/application/init', json={'graph_id': '43'}, headers=self.headers).status_code, 403)
            self.assertEqual(self.client.post('/init', json={'graph_id': '42'}).status_code, 400)
            self.assertEqual(self.client.post('/init', json=[], headers=self.headers).status_code, 400)
            self.assertEqual(self.client.post('/init', json={'graph_id': '42', 'message': 'x' * 12001}, headers=self.headers).status_code, 400)
            self.assertEqual(self.client.post('/init', json={'graph_id': '42'}, headers={'X-Session-ID': '../bad'}).status_code, 400)
            get_graph.assert_not_called()

    def test_retrieval_only_initialization_and_chat(self):
        with patch('dcrai.web.app.repo.get_graph', return_value=Element('dcrgraph', title='Demo')), \
             patch('dcrai.web.app.repo.create_simulation', return_value='sim'), \
             patch('dcrai.web.app.repo.get_events', return_value=[]), \
             patch('dcrai.web.app.retrieval_runtime.is_retrieval', return_value=True), \
             patch('dcrai.web.app.retrieval_runtime.initialize', side_effect=lambda state, events: state.update(retrieval_mode=True) or {'faq': True}), \
             patch('dcrai.web.app.ilog.start'), \
             patch('dcrai.web.app.reliability_runtime.run', return_value={'response': 'ok'}) as run:
            self.assertEqual(self.client.post('/init', json={'graph_id': '42'}, headers=self.headers).status_code, 200)
            self.assertEqual(self.client.post('/chat', json={}, headers=self.headers).status_code, 400)
            headers = {**self.headers, 'X-Conversation-Request-ID': 'request-1'}
            self.assertEqual(self.client.post('/chat', json={'message': 'hello'}, headers=headers).get_json()['response'], 'ok')
            run.assert_called_once()

    def test_capacity_rejects_new_sessions_without_displacing_existing(self):
        with patch('dcrai.web.app.MAX_SESSIONS', 1), \
             patch('dcrai.web.app.repo.get_graph', return_value=None):
            self.assertEqual(self.client.post('/init', json={'graph_id': '42'}, headers=self.headers).status_code, 404)
            other = {'X-Session-ID': 'another-session'}
            self.assertEqual(self.client.post('/init', json={'graph_id': '42'}, headers=other).status_code, 503)
            self.assertIn('test-session', self.app.extensions['pilot_sessions'])

    def test_health_is_local_and_requires_valid_bundle(self):
        self.assertEqual(self.client.get('/health/live').status_code, 200)
        with patch.dict('os.environ', {'KNOWLEDGE_BUNDLE_DIR': '/fake'}), \
             patch('faq_search.knowledge_release.validate') as validate:
            self.assertEqual(self.client.get('/health/ready').status_code, 200)
            validate.assert_called_once_with('/fake')
            validate.side_effect = ValueError('broken')
            self.assertEqual(self.client.get('/health/ready').status_code, 503)

    def test_operational_logs_exclude_message_query_and_credentials(self):
        with self.assertLogs('dcrai.web.app', level='INFO') as logs:
            response = self.client.post('/unknown?medical=fictional-sensitive-value',
                                        json={'message': 'fictional-private-message'},
                                        headers={**self.headers, 'Authorization': 'Bearer fictional-key'})
        text = '\n'.join(logs.output)
        self.assertIn('request_complete', text)
        for forbidden in ('fictional-sensitive-value', 'fictional-private-message', 'fictional-key', 'test-session'):
            self.assertNotIn(forbidden, text)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')


if __name__ == '__main__':
    unittest.main()
