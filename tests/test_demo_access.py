import base64
import unittest
from unittest.mock import patch

from werkzeug.security import generate_password_hash
from werkzeug.test import Client
from werkzeug.wrappers import Response

from dcrai.web.access import DemoAccess, PASSWORD_METHOD


class DemoAccessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.password_hash = generate_password_hash('fictional-password', method=PASSWORD_METHOD)

    def setUp(self):
        self.access = DemoAccess(Response('ok'), 'colleagues', self.password_hash)
        self.client = Client(self.access, Response)

    def authorization(self, password='fictional-password', username='colleagues'):
        encoded = base64.b64encode(f'{username}:{password}'.encode()).decode()
        return {'Authorization': 'Basic ' + encoded}

    def test_only_liveness_is_public(self):
        self.assertEqual(self.client.get('/health/live').status_code, 200)
        for path in ('/demo', '/api/config', '/health/ready', '/application', '/health/live/extra'):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 401)
            self.assertIn('Basic', response.headers['WWW-Authenticate'])
            self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertEqual(self.client.post('/health/live').status_code, 401)

    def test_valid_login_and_cache_do_not_repeat_password_hashing(self):
        with patch('dcrai.web.access.check_password_hash', wraps=__import__('werkzeug.security', fromlist=['check_password_hash']).check_password_hash) as verify:
            for _ in range(2):
                self.assertEqual(self.client.get('/demo', headers=self.authorization()).status_code, 200)
            verify.assert_called_once()
        self.assertTrue(all(isinstance(key, bytes) for key in self.access.cache))
        self.assertNotIn('fictional-password', repr(self.access.cache))

    def test_invalid_or_malformed_credentials_do_not_gain_access(self):
        headers = [self.authorization(password='wrong'), self.authorization(username='someone-else'),
                   {'Authorization': 'Basic invalid!!!'}, {'Authorization': 'Bearer token'},
                   {'Authorization': 'Basic ' + 'a' * 5000}]
        for item in headers:
            self.assertEqual(self.client.get('/demo', headers=item).status_code, 401)

    def test_retired_nginx_hash_fails_startup(self):
        with self.assertRaises(ValueError):
            DemoAccess(Response('ok'), 'colleagues', '$apr1$fictional$hash')
