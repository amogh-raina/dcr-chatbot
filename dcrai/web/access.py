"""Shared demo access for the app service, independent of simulated MitID."""
import hashlib
import hmac
import re
import secrets
import threading
import time
from collections import OrderedDict

from werkzeug.security import check_password_hash
from werkzeug.wrappers import Request, Response

PASSWORD_METHOD = 'pbkdf2:sha256:600000'


def validate_credentials(username, password_hash):
    if (not isinstance(username, str) or not username.strip() or ':' in username
            or len(username) > 128 or not isinstance(password_hash, str)
            or not re.fullmatch(r'pbkdf2:sha256:600000\$[A-Za-z0-9]{16,64}\$[a-f0-9]{64}', password_hash)):
        raise ValueError('Set DEMO_USERNAME and generate DEMO_PASSWORD_HASH using the local setup guide')


class DemoAccess:
    """Bounded access cache stores keyed digests, never plaintext credentials."""

    def __init__(self, application, username, password_hash):
        validate_credentials(username, password_hash)
        self.application = application
        self.username = username.encode('utf-8')
        self.password_hash = password_hash
        self.cache = OrderedDict()
        self.cache_key = secrets.token_bytes(32)
        self.lock = threading.Lock()

    def authorized(self, request):
        if len(request.headers.get('Authorization', '')) > 4096:
            return False
        credentials = request.authorization
        if credentials is None or credentials.type.lower() != 'basic':
            return False
        username, password = credentials.username, credentials.password
        if (not isinstance(username, str) or not isinstance(password, str)
                or not hmac.compare_digest(username.encode('utf-8'), self.username)):
            return False
        token = hmac.digest(self.cache_key, password.encode('utf-8'), hashlib.sha256)
        now = time.monotonic()
        with self.lock:
            if self.cache.get(token, 0) > now:
                self.cache.move_to_end(token)
                return True
            if not check_password_hash(self.password_hash, password):
                return False
            self.cache[token] = now + 300
            self.cache.move_to_end(token)
            while len(self.cache) > 128:
                self.cache.popitem(last=False)
        return True

    def __call__(self, environ, start_response):
        request = Request(environ)
        if ((request.path == '/health/live' and request.method in ('GET', 'HEAD'))
                or self.authorized(request)):
            return self.application(environ, start_response)
        response = Response('Demo sign-in required.', status=401, content_type='text/plain', headers={
            'WWW-Authenticate': 'Basic realm="DCR demo", charset="UTF-8"',
            'Cache-Control': 'no-store',
        })
        return response(environ, start_response)
