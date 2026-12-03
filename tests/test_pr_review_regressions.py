"""Regressions found while reviewing the retrieval branch against main."""
import os
import socket
import threading
import unittest
from unittest.mock import patch

from flask import Flask

from dcrai.application import application_runtime
from tests import test_retrieval_runtime as fixture


class CitationRoundtripTests(unittest.TestCase):
    def test_citation_survives_compact_transport_and_user_selection(self):
        case = fixture.RetrievalRuntimeTests()
        case.setUp()
        try:
            case.dcr.api = [
                fixture.candidate(f'FAQ_{n}', f'Question {n}?', f'Answer {n}.', f'Source section {n}')
                for n in (21, 11)
            ]
            prompt = case.send(message='a documentation question')
            answer = case.reply(prompt, 'FAQ_21')
            self.assertEqual(answer['answer']['citation'], 'Source section 21')
        finally:
            case.doCleanups()


class OfflineTestIsolationTests(unittest.TestCase):
    @unittest.skipIf(os.getenv('RUN_RETRIEVAL_EVAL') == '1', 'integration tests allow model downloads')
    def test_fixture_cleanup_does_not_remove_the_suite_network_guard(self):
        with patch('socket.socket.connect', return_value=None):
            pass
        patch.stopall()
        with socket.socket() as connection:
            with self.assertRaisesRegex(RuntimeError, 'Network disabled in unit tests'):
                connection.connect(('127.0.0.1', 1))


class SessionConcurrencyTests(unittest.TestCase):
    def exercise(self, second_sid):
        app = Flask(__name__)
        store = {sid: {'application_answers': []} for sid in ('first', 'second')}
        application_runtime.install(app, store, lambda: {})
        entered, released, second_entered = threading.Event(), threading.Event(), threading.Event()
        responses = {}

        def ask(state, data):
            if data['message'] == 'slow':
                entered.set()
                if not released.wait(5):
                    raise RuntimeError('test did not release request')
            else:
                second_entered.set()
            return {'status': 'answer'}

        def send(sid, message):
            with app.test_client() as client:
                response = client.post('/application/ask', json={'message': message}, headers={'X-Session-ID': sid, 'X-Conversation-Request-ID': message})
                responses[message] = response.status_code

        first = threading.Thread(target=send, args=('first', 'slow'), daemon=True)
        second = threading.Thread(target=send, args=(second_sid, 'fast'), daemon=True)
        with patch.object(application_runtime, 'ask', new=ask):
            try:
                first.start()
                self.assertTrue(entered.wait(2), 'first request never entered the application')
                second.start()
                if second_sid == 'first':
                    self.assertFalse(second_entered.wait(0.1), 'same-session operations overlapped')
                else:
                    self.assertTrue(second_entered.wait(2), 'one session blocked another session')
            finally:
                released.set()
                first.join(3)
                if second.ident is not None:
                    second.join(3)
        self.assertFalse(first.is_alive())
        self.assertFalse(second.is_alive())
        self.assertEqual(responses, {'slow': 200, 'fast': 200})

    def test_a_slow_session_does_not_block_another_session(self):
        self.exercise('second')

    def test_requests_in_the_same_session_are_serialized(self):
        self.exercise('first')


if __name__ == '__main__':
    unittest.main()
