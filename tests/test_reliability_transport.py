"""Local controllable network checks; no model calls, dotenv or downloaded weights."""
import asyncio
import _socket
import gzip
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import time
import unittest
import socket
from unittest.mock import patch

import httpx

from dcrai import reliability as rel
from dcrai.dcr import dcr_repository as repo


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        if self.path == '/stall':
            time.sleep(.7)
        elif self.path.startswith('/delay/'):
            time.sleep(float(self.path.rsplit('/', 1)[-1]))
        body = b'x' * 256 if self.path == '/large' else b'{"ok":true}'
        if self.path == '/trickle':
            body = b' ' * 100
        if self.path == '/gzip':
            body = gzip.compress(body)
        try:
            self.send_response(200)
            self.send_header('Content-Length', str(len(body)))
            if self.path == '/gzip':
                self.send_header('Content-Encoding', 'gzip')
                self.send_header('X-DCR-simulation-ID', 'fictional-simulation')
            self.end_headers()
            if self.path == '/trickle':
                for byte in body:
                    self.wfile.write(bytes([byte]))
                    self.wfile.flush()
                    time.sleep(.025)
            else:
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            self.server.disconnected.set()


class DeadlineTransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.server = ThreadingHTTPServer(('127.0.0.1', 0), _Handler)
        except PermissionError:
            raise unittest.SkipTest('Sandbox blocks loopback binding; run the local-server checks with network permission')
        cls.server.daemon_threads = True
        cls.server.disconnected = threading.Event()
        cls.thread = threading.Thread(target=cls.server.serve_forever,
                                      kwargs={'poll_interval': .02}, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.server.server_port}'
        offline_guard = socket.socket.connect
        def loopback_only(sock, address):
            if address == ('127.0.0.1', cls.server.server_port):
                return _socket.socket.connect(sock, address)
            return offline_guard(sock, address)
        cls.socket_patch = patch('socket.socket.connect', loopback_only)
        cls.socket_patch.start()

    @classmethod
    def tearDownClass(cls):
        rel.close()
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=1)
        cls.socket_patch.stop()

    def tearDown(self):
        rel.close()

    def test_success_preserves_response_contract(self):
        with rel.TurnDeadline(timeout=1, reserve=0):
            response = rel.request('GET', self.base, timeout=.5)
        self.assertEqual(response.json(), {'ok': True})
        self.assertEqual(response.status_code, 200)
        response.raise_for_status()

    def test_compressed_json_decodes_once_and_retains_dcr_headers(self):
        with rel.TurnDeadline(timeout=1, reserve=0):
            response = rel.request('GET', self.base + '/gzip', timeout=.5)
        self.assertEqual(response.json(), {'ok': True})
        self.assertEqual(response.content, b'{"ok":true}')
        self.assertNotIn('content-encoding', response.headers)
        self.assertEqual(int(response.headers['content-length']), len(response.content))
        self.assertEqual(response.headers['X-DCR-simulation-ID'], 'fictional-simulation')

    def test_stalled_headers_cancel_before_socket_inactivity_limit(self):
        began = time.monotonic()
        with rel.TurnDeadline(timeout=.2, reserve=0) as turn:
            with self.assertRaises(rel.DeadlineExceeded):
                rel.request('GET', self.base + '/stall', timeout=10, stage='headers')
            self.assertTrue(turn.cancelled)
            with self.assertRaises(rel.DeadlineExceeded):
                rel.ensure_active('late_commit')
        self.assertLess(time.monotonic() - began, .5)

    def test_trickled_body_does_not_extend_absolute_deadline_and_closes_socket(self):
        self.server.disconnected.clear()
        began = time.monotonic()
        with rel.TurnDeadline(timeout=.2, reserve=0):
            with self.assertRaises(rel.DeadlineExceeded):
                rel.request('GET', self.base + '/trickle', timeout=10, stage='body')
        self.assertLess(time.monotonic() - began, .5)
        self.assertTrue(self.server.disconnected.wait(timeout=1))

    def test_metadata_and_retry_share_operation_budget(self):
        began = time.monotonic()
        with rel.TurnDeadline(timeout=1, reserve=0) as turn:
            with self.assertRaises(rel.DeadlineExceeded):
                with rel.operation(.23, stage='generation'):
                    rel.request('GET', self.base + '/delay/0.14', stage='metadata')
                    rel.request('GET', self.base + '/delay/0.14', stage='retry')
            self.assertTrue(turn.cancelled)
        self.assertLess(time.monotonic() - began, .45)

    def test_response_body_limit_is_enforced(self):
        with rel.TurnDeadline(timeout=1, reserve=0):
            with self.assertRaises(rel.TransportError) as found:
                rel.request('GET', self.base + '/large', body_limit=64)
        self.assertEqual(found.exception.code, 'response_too_large')

    def test_admission_waits_for_actual_cancellation_cleanup(self):
        bridge = rel._HTTPBridge()
        gate = asyncio.Event()
        entered = threading.Event()
        started = 0

        async def hanging(*_args, **_kwargs):
            nonlocal started
            started += 1
            if started == 16:
                entered.set()
            try:
                await asyncio.Future()
            finally:
                await gate.wait()

        def call():
            try:
                bridge.request('GET', self.base, .1, 64, 'test')
            except rel.DeadlineExceeded:
                return 'timeout'

        try:
            with patch.object(bridge, '_fetch', hanging), ThreadPoolExecutor(max_workers=16) as pool:
                jobs = [pool.submit(call) for _ in range(16)]
                self.assertTrue(entered.wait(timeout=1))
                self.assertEqual([job.result(timeout=1) for job in jobs], ['timeout'] * 16)
                with self.assertRaises(rel.BusyError):
                    bridge.request('GET', self.base, .1, 64, 'test')
                bridge._loop.call_soon_threadsafe(gate.set)
                end = time.monotonic() + 1
                while bridge._admission._value != 16 and time.monotonic() < end:
                    time.sleep(.01)
                self.assertEqual(bridge._admission._value, 16)
        finally:
            bridge._loop.call_soon_threadsafe(gate.set)
            bridge.close()

    def test_resolver_queue_and_threads_remain_bounded(self):
        resolver = rel._BoundedResolver()
        release, all_running = threading.Event(), threading.Event()
        count_lock = threading.Lock()
        running = 0

        def blocked_dns():
            nonlocal running
            with count_lock:
                running += 1
                if running == 8:
                    all_running.set()
            release.wait(timeout=2)
            return 'resolved'

        try:
            first = [resolver.submit(blocked_dns) for _ in range(8)]
            self.assertTrue(all_running.wait(timeout=1))
            queued = [resolver.submit(blocked_dns) for _ in range(8)]
            self.assertEqual(len(resolver._workers), 8)
            self.assertEqual(resolver._jobs.qsize(), 8)
            with self.assertRaises(rel.BusyError):
                resolver.submit(blocked_dns)
            for future in queued:
                future.cancel()
            self.assertEqual(resolver._jobs.qsize(), 8)
            release.set()
            self.assertEqual([future.result(timeout=1) for future in first], ['resolved'] * 8)
        finally:
            release.set()
            resolver.shutdown(wait=True, cancel_futures=True)

    def test_startup_lock_wait_is_bounded_by_turn_budget(self):
        rel._bridge_lock.acquire()
        began = time.monotonic()
        try:
            with rel.TurnDeadline(timeout=.06, reserve=0):
                with self.assertRaises(rel.DeadlineExceeded):
                    rel.request('GET', self.base)
        finally:
            rel._bridge_lock.release()
        self.assertLess(time.monotonic() - began, .2)

    def test_slow_client_startup_uses_one_bridge_and_respects_short_deadline(self):
        original = httpx.AsyncClient
        calls = []
        def slow_client(*args, **kwargs):
            calls.append(1)
            time.sleep(.2)
            return original(*args, **kwargs)
        began = time.monotonic()
        with patch('httpx.AsyncClient', side_effect=slow_client):
            with rel.TurnDeadline(timeout=.06, reserve=0):
                with self.assertRaises(rel.DeadlineExceeded):
                    rel.request('GET', self.base)
            self.assertLess(time.monotonic() - began, .16)
            first_bridge = rel._bridge
            with rel.TurnDeadline(timeout=1, reserve=0):
                self.assertEqual(rel.request('GET', self.base).status_code, 200)
            self.assertIs(first_bridge, rel._bridge)
            self.assertEqual(len(calls), 1)


class DCRDeadlineTests(unittest.TestCase):
    def setUp(self):
        self.state = {'root_url': 'http://example.invalid/', 'api_key': 'fictional-test-key',
                      'graph_id': '1', 'simulation_id': 2,
                      'event_roles': {'FAQ_Input': 'Robot'},
                      'simulation_state': {'events': [{'id': 'FAQ_Input', 'executed': False,
                                                       'enabled': True, 'value': None}]}}

    def test_write_marker_retains_unknown_timeout_and_does_not_repeat(self):
        with patch.object(rel, 'request', side_effect=rel.DeadlineExceeded('dcr_request')) as send:
            with rel.TurnDeadline(self.state) as turn:
                with self.assertRaises(rel.DeadlineExceeded):
                    repo.execute_raw_event(self.state, 'FAQ_Input', 'fictional question')
                self.assertEqual(turn.pending_dcr_write['event_id'], 'FAQ_Input')
                self.assertEqual(turn.pending_dcr_write['before']['executed'], False)
                self.assertEqual(turn.dcr_writes_confirmed, 0)
            self.assertEqual(send.call_count, 1)

    def test_only_confirmed_204_clears_write_marker(self):
        for status in (204, 400, 500):
            response = httpx.Response(status, request=httpx.Request('POST', 'http://example.invalid/'))
            with self.subTest(status=status), patch.object(rel, 'request', return_value=response):
                with rel.TurnDeadline(self.state) as turn:
                    result = repo.execute_raw_event(self.state, 'FAQ_Input', 'fictional question')
                    self.assertEqual(result, status == 204)
                    self.assertEqual(turn.pending_dcr_write is None, status == 204)
                    self.assertEqual(turn.dcr_writes_confirmed, int(status == 204))

    def test_expired_parse_cannot_publish_event_roles(self):
        with rel.TurnDeadline(self.state) as turn:
            response = unittest.mock.Mock(status_code=200)
            def decode():
                turn.cancel('parse')
                return {'events': [{'id': 'new', 'roles': 'Robot'}]}
            response.json.side_effect = decode
            with patch.object(rel, 'request', return_value=response):
                with self.assertRaises(rel.DeadlineExceeded):
                    repo.get_raw_events(self.state)
        self.assertNotIn('new', self.state['event_roles'])

    def test_legacy_requests_path_is_preserved_without_deadline(self):
        with patch.object(repo._session, 'get') as get, patch.object(rel, 'request') as send:
            get.return_value.status_code = 200
            get.return_value.json.return_value = {'events': []}
            repo.get_raw_events(self.state)
        get.assert_called_once()
        send.assert_not_called()
