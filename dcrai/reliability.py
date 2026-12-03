"""Absolute turn deadlines and bounded cancellable HTTP; no background state writes.

Only request/response bytes cross the networking bridge. Session/DCR publication
remains on the Flask caller thread, after ``ensure_active`` accepts the result.
"""
import asyncio
import atexit
from concurrent.futures import Future, InvalidStateError, ThreadPoolExecutor, TimeoutError as FutureTimeout
from contextlib import contextmanager
from contextvars import ContextVar
import queue
import threading
import time

import httpx


MODEL_BODY_LIMIT = 1024 * 1024
METADATA_BODY_LIMIT = 16 * MODEL_BODY_LIMIT
DCR_BODY_LIMIT = 8 * MODEL_BODY_LIMIT
_turn = ContextVar('conversation_turn_deadline', default=None)
_operation = ContextVar('conversation_operation_deadline', default=None)


class DeadlineExceeded(TimeoutError):
    def __init__(self, stage='operation'):
        super().__init__('Conversation deadline exceeded')
        self.stage = stage
        self.code = 'timeout'


class TransportError(RuntimeError):
    def __init__(self, code='transport_error', stage='network', status_code=None):
        super().__init__('Conversation dependency request failed')
        self.code, self.stage, self.status_code = code, stage, status_code


class BusyError(TransportError):
    def __init__(self, stage='network'):
        super().__init__('busy', stage)


class RecoveryRequired(TransportError):
    def __init__(self, stage='dcr_write'):
        super().__init__('dcr_outcome_unknown', stage)


class TurnDeadline:
    """A request-local budget, created before acquiring the session lock."""
    def __init__(self, state=None, timeout=45, reserve=1):
        if timeout <= 0 or reserve < 0 or reserve >= timeout:
            raise ValueError('Invalid turn deadline')
        self.started = time.monotonic()
        self.response_deadline = self.started + timeout
        self.deadline = self.response_deadline - reserve
        self.state = state
        self.cancelled = False
        self.failure_stage = None
        self.pending_dcr_write = None
        self.dcr_writes_confirmed = 0

    def __enter__(self):
        self._token = _turn.set(self)
        return self

    def __exit__(self, kind, error, tb):
        if isinstance(error, DeadlineExceeded):
            self.cancel(error.stage)
        _turn.reset(self._token)

    def cancel(self, stage='operation'):
        self.cancelled = True
        self.failure_stage = self.failure_stage or stage

    def mark_dcr_write(self, event_id, value=None, before=None):
        ensure_active('dcr_write')
        self.pending_dcr_write = {
            'event_id': event_id, 'expected_value': value,
            'before': {k: before.get(k) for k in ('executed', 'value', 'pending', 'enabled')}
                      if isinstance(before, dict) else None,
        }

    def confirm_dcr_write(self):
        self.pending_dcr_write = None
        self.dcr_writes_confirmed += 1


def current():
    return _turn.get()


def active():
    return current() is not None


def remaining():
    deadlines = [value for value in (
        current().deadline if current() else None, _operation.get()) if value is not None]
    return max(0., min(deadlines) - time.monotonic()) if deadlines else float('inf')


def _expired(stage):
    if current():
        current().cancel(stage)
    return DeadlineExceeded(stage)


def ensure_active(stage='operation'):
    turn = current()
    if (turn and turn.cancelled) or remaining() <= 0:
        raise _expired(turn.failure_stage if turn and turn.failure_stage else stage)


@contextmanager
def operation(timeout, stage='model'):
    """Share one cap across metadata, request attempts and parsing."""
    ensure_active(stage)
    if timeout <= 0:
        raise _expired(stage)
    deadline = time.monotonic() + min(float(timeout), remaining())
    token = _operation.set(deadline)
    try:
        yield
        ensure_active(stage)
    except DeadlineExceeded as error:
        if current():
            current().cancel(error.stage)
        raise
    finally:
        _operation.reset(token)


class _BoundedResolver(ThreadPoolExecutor):
    """asyncio-compatible DNS executor with a real bounded queue and daemon workers.

    OS DNS calls cannot be forcibly canceled. Eight running calls and eight
    queued calls are the maximum retained work; a stuck resolver fails closed
    instead of accumulating threads or preventing interpreter shutdown.
    """
    def __init__(self):
        # asyncio requires a ThreadPoolExecutor instance. Override its public
        # submit/shutdown methods to avoid its unbounded work queue and atexit join.
        self._jobs = queue.Queue(maxsize=8)
        self._stop = threading.Event()
        self._workers = []
        for index in range(8):
            worker = threading.Thread(target=self._run, name=f'conversation-dns-{index}', daemon=True)
            worker.start()
            self._workers.append(worker)

    def submit(self, fn, /, *args, **kwargs):
        if self._stop.is_set():
            raise RuntimeError('Resolver is closed')
        future = Future()
        try:
            self._jobs.put_nowait((future, fn, args, kwargs))
        except queue.Full as error:
            raise BusyError('dns_queue') from error
        return future

    def _run(self):
        while not self._stop.is_set():
            try:
                future, fn, args, kwargs = self._jobs.get(timeout=.1)
            except queue.Empty:
                continue
            try:
                if future.set_running_or_notify_cancel():
                    try:
                        future.set_result(fn(*args, **kwargs))
                    except BaseException as error:
                        future.set_exception(error)
            finally:
                self._jobs.task_done()

    def shutdown(self, wait=True, *, cancel_futures=False):
        self._stop.set()
        while True:
            try:
                future, _, _, _ = self._jobs.get_nowait()
            except queue.Empty:
                break
            future.cancel()
            self._jobs.task_done()
        if wait:
            for worker in self._workers:
                worker.join(timeout=.1)


class _HTTPBridge:
    def __init__(self):
        self._admission = threading.BoundedSemaphore(16)
        self._ready = threading.Event()
        self._closed = False
        self._thread = threading.Thread(target=self._run, name='conversation-http', daemon=True)
        self._thread.start()

    def _run(self):
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._resolver = _BoundedResolver()
        self._loop.set_default_executor(self._resolver)
        self._semaphore = asyncio.Semaphore(8)
        self._client = httpx.AsyncClient(limits=httpx.Limits(max_connections=8, max_keepalive_connections=8),
                                         follow_redirects=False)
        self._stopping = False
        def ready():
            self._ready.set()
            if self._closed:
                self._begin_shutdown()
        self._loop.call_soon(ready)
        self._loop.run_forever()
        self._resolver.shutdown(wait=False, cancel_futures=True)
        self._loop.close()

    async def _fetch(self, method, url, seconds, body_limit, **kwargs):
        # Loop clock and monotonic clock need not share an epoch.
        async with asyncio.timeout_at(self._loop.time() + seconds):
            async with self._semaphore:
                async with self._client.stream(method, url, timeout=seconds, **kwargs) as response:
                    chunks, size = [], 0
                    async for chunk in response.aiter_bytes():
                        size += len(chunk)
                        if size > body_limit:
                            raise TransportError('response_too_large', 'response_body')
                        chunks.append(chunk)
                    # aiter_bytes already decoded content compression. Reusing
                    # wire encoding/framing would decode twice or advertise the
                    # compressed length for the now-decoded buffered body.
                    headers = response.headers.copy()
                    for name in ('content-encoding', 'content-length', 'transfer-encoding'):
                        headers.pop(name, None)
                    return httpx.Response(response.status_code, headers=headers,
                                          content=b''.join(chunks), request=response.request)

    def _submit(self, *args, **kwargs):
        result = Future()

        def schedule():
            if result.cancelled():
                self._admission.release()
                return
            task = self._loop.create_task(self._fetch(*args, **kwargs))

            def finished(done):
                # Release after the actual Task's socket cleanup, even if it was
                # canceled before entering the coroutine body.
                self._admission.release()
                try:
                    value = done.result()
                except asyncio.CancelledError:
                    result.cancel()
                except BaseException as error:
                    try:
                        result.set_exception(error)
                    except InvalidStateError:
                        pass  # Caller canceled while this loop callback completed.
                else:
                    try:
                        result.set_result(value)
                    except InvalidStateError:
                        pass

            task.add_done_callback(finished)
            result.add_done_callback(lambda done: self._loop.call_soon_threadsafe(task.cancel)
                                     if done.cancelled() else None)

        self._loop.call_soon_threadsafe(schedule)
        return result

    def request(self, method, url, seconds, body_limit, stage, **kwargs):
        began = time.monotonic()
        if not self._ready.wait(timeout=min(1., seconds)):
            if time.monotonic() - began >= seconds:
                raise _expired(stage)
            raise BusyError('network_startup')
        seconds -= time.monotonic() - began
        if seconds <= 0:
            raise _expired(stage)
        if self._closed or not self._admission.acquire(blocking=False):
            raise BusyError(stage)
        future = None
        try:
            future = self._submit(method, url, seconds, body_limit, **kwargs)
            return future.result(timeout=seconds)
        except FutureTimeout as error:
            if future:
                future.cancel()
            raise _expired(stage) from error
        except httpx.TimeoutException as error:
            raise _expired(stage) from error
        except (httpx.HTTPError, OSError) as error:
            raise TransportError('transport_error', stage) from error
        except (DeadlineExceeded, TransportError):
            raise
        except Exception as error:
            # Async networking may group DNS/connect errors in an ExceptionGroup.
            # Expose only a safe typed failure, never transport response details.
            raise TransportError('transport_error', stage) from error
        finally:
            if future is None:
                self._admission.release()

    def _begin_shutdown(self):
        if self._stopping:
            return
        self._stopping = True
        async def stop():
            tasks = [task for task in asyncio.all_tasks() if task is not asyncio.current_task()]
            for task in tasks:
                task.cancel()
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
            await self._client.aclose()
            self._loop.stop()
        self._loop.create_task(stop())

    def close(self):
        if self._closed:
            return
        self._closed = True
        if self._thread.is_alive() and self._ready.is_set():
            self._loop.call_soon_threadsafe(self._begin_shutdown)
            self._thread.join(timeout=.5)


_bridge = None
_bridge_lock = threading.Lock()


def request(method, url, *, timeout=None, body_limit=MODEL_BODY_LIMIT, stage='network', **kwargs):
    """One request, no retries, under the current operation/turn absolute cap."""
    global _bridge
    ensure_active(stage)
    seconds = min(float(timeout) if timeout is not None else 30., remaining())
    if seconds <= 0:
        raise _expired(stage)
    if body_limit <= 0:
        raise ValueError('Invalid body limit')
    started = time.monotonic()
    if not _bridge_lock.acquire(timeout=min(1., seconds)):
        ensure_active(stage)
        raise BusyError('network_startup')
    try:
        if _bridge is None:
            _bridge = _HTTPBridge()
    finally:
        _bridge_lock.release()
    seconds = min(seconds - (time.monotonic() - started), remaining())
    if seconds <= 0:
        raise _expired(stage)
    result = _bridge.request(method, url, seconds, body_limit, stage, **kwargs)
    ensure_active(stage)
    return result


def close():
    global _bridge
    with _bridge_lock:
        bridge, _bridge = _bridge, None
    if bridge:
        bridge.close()


atexit.register(close)
