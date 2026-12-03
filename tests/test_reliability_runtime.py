"""Offline publication/recovery boundaries; no DCR, models or applicant data."""
import copy
import threading
import unittest
from unittest.mock import Mock, patch

from dcrai import reliability
from dcrai.chat import reliability_runtime as runtime
from dcrai.dcr import dcr_repository as repo


def events(*, triage=True, executed=False, value=None):
    return {'events': [
        {'id': 'FAQ_Triage', 'enabled': triage, 'executed': False, 'value': None},
        {'id': 'FAQ_UserQuestion', 'enabled': False, 'executed': executed, 'value': value},
    ]}


def session():
    return {'simulation_id': 123, 'conversation_v3': {'active': 'old topic'},
            'conversation_language': 'en', 'retrieval_prompt': {'id': 'accepted-prompt'},
            'simulation_state': events(), 'turn': 0}


class ReliabilityRuntimeTests(unittest.TestCase):
    def test_accepted_result_atomically_publishes_draft(self):
        state = session()
        original_context = state['conversation_v3']
        def turn(work, data):
            self.assertIsNot(work, state)
            self.assertIsNot(work['conversation_v3'], original_context)
            work['conversation_v3']['active'] = data['topic']
            work['retrieval_prompt'] = {'id': 'new-prompt'}
            return {'faq': True, 'status': 'answer', 'response': 'Fictional mapped answer'}
        result = runtime.run(state, {'topic': 'new topic'}, turn)
        self.assertEqual(original_context['active'], 'old topic')
        self.assertEqual(state['conversation_v3']['active'], 'new topic')
        self.assertEqual(state['retrieval_prompt']['id'], 'new-prompt')
        self.assertEqual(state['_reliability_view']['response'], result['response'])
        self.assertFalse(state.get('_reliability_pause'))

    def test_unavailable_result_preserves_usable_context_and_safe_failure(self):
        state = session()
        def turn(work, _data):
            work['conversation_v3']['active'] = 'unaccepted rewrite'
            work['conversation_language'] = 'da'
            work['known_cache'] = 'refreshed'
            reliability.current().last_model_failure = {
                'code': 'invalid_json', 'stage': 'model_json', 'attempt': 2, 'retryable': False}
            return {'faq': True, 'status': 'unavailable', 'response': 'Please try again.'}
        result = runtime.run(state, {}, turn)
        self.assertEqual(state['conversation_v3']['active'], 'old topic')
        self.assertEqual(state['conversation_language'], 'en')
        self.assertEqual(result['failure']['code'], 'invalid_json')
        self.assertEqual(state['known_cache'], 'refreshed')
        self.assertFalse(state.get('_reliability_pause'))

    def test_cancelled_result_cannot_publish_context_prompt_or_cache(self):
        state = session()
        before = copy.deepcopy(state)
        def turn(work, _data):
            work['conversation_v3']['active'] = 'late rewrite'
            work['retrieval_prompt'] = {'id': 'late-prompt'}
            work['late_cache'] = 'must not publish'
            reliability.current().cancel('model_result')
            return {'faq': True, 'status': 'answer', 'response': 'Late answer'}
        result = runtime.run(state, {}, turn)
        self.assertEqual(result['status'], 'timeout')
        self.assertFalse(result['recovery_required'])
        self.assertEqual(state['conversation_v3'], before['conversation_v3'])
        self.assertEqual(state['retrieval_prompt'], before['retrieval_prompt'])
        self.assertNotIn('late_cache', state)

    def test_lock_wait_has_a_deadline_without_running_handler(self):
        state = session()
        lock = Mock()
        lock.acquire.return_value = False
        function = Mock()
        result = runtime.run(state, {}, function, lock=lock)
        self.assertEqual(result['failure'], {'code': 'timeout', 'stage': 'session_lock'})
        function.assert_not_called()
        lock.release.assert_not_called()
        self.assertGreater(lock.acquire.call_args.kwargs['timeout'], 0)
        self.assertLessEqual(lock.acquire.call_args.kwargs['timeout'], 44)

    def test_uncertain_post_pauses_without_publishing_or_replaying(self):
        state = session()
        def turn(work, _data):
            work['conversation_v3']['active'] = 'unaccepted rewrite'
            reliability.current().mark_dcr_write('FAQ_UserQuestion', 'fictional question',
                                                   before={'executed': False, 'value': None})
            raise reliability.DeadlineExceeded('dcr_write')
        with patch.object(repo, 'execute_raw_event') as execute:
            result = runtime.run(state, {}, turn)
            blocked = Mock()
            again = runtime.run(state, {}, blocked)
        self.assertTrue(result['recovery_required'])
        self.assertEqual(state['conversation_v3']['active'], 'old topic')
        self.assertEqual(state['_reliability_pause']['pending']['event_id'], 'FAQ_UserQuestion')
        self.assertTrue(again['recovery_required'])
        blocked.assert_not_called()
        execute.assert_not_called()

    def test_failure_after_confirmed_write_requires_authoritative_recovery(self):
        state = session()
        def turn(_work, _data):
            reliability.current().confirm_dcr_write()
            raise reliability.DeadlineExceeded('answerability')
        result = runtime.run(state, {}, turn)
        self.assertTrue(result['recovery_required'])
        self.assertIn('_reliability_pause', state)

    def check_recovery(self, state, payload):
        with patch.object(repo, 'get_raw_events', return_value=payload) as read, \
                patch.object(repo, 'execute_raw_event') as raw_write, \
                patch.object(repo, 'execute_event') as write, \
                patch.object(repo, 'create_simulation') as create:
            result = runtime.recover(state)
        read.assert_called_once_with(state)
        raw_write.assert_not_called()
        write.assert_not_called()
        create.assert_not_called()
        return result

    def test_missing_or_unchanged_before_snapshot_cannot_prove_a_post(self):
        cases = [None, {}, {'executed': True}, {'value': 'fictional question'},
                 {'executed': None, 'value': None}, {'executed': 0, 'value': None},
                 {'executed': True, 'value': 'fictional question'}]
        for before in cases:
            with self.subTest(before=before):
                state = session()
                state['_reliability_pause'] = {'reason': 'timeout', 'pending': {
                    'event_id': 'FAQ_UserQuestion', 'expected_value': 'fictional question', 'before': before}}
                result = self.check_recovery(state, events(executed=True, value='fictional question'))
                self.assertTrue(result['recovery_required'])
                self.assertTrue(result['restart_available'])
                self.assertIn('_reliability_pause', state)

    def test_proven_post_and_ready_triage_resume_without_reexecution(self):
        state = session()
        state['_reliability_pause'] = {'reason': 'timeout', 'pending': {
            'event_id': 'FAQ_UserQuestion', 'expected_value': 'fictional question',
            'before': {'executed': False, 'value': None}}}
        result = self.check_recovery(state, events(executed=True, value='fictional question'))
        self.assertEqual(result['status'], 'recovered')
        self.assertFalse(result['recovery_required'])
        self.assertNotIn('_reliability_pause', state)
        self.assertNotIn('retrieval_prompt', state)
        self.assertEqual(state['simulation_state']['events'][1]['value'], 'fictional question')

    def test_proven_post_without_ready_triage_stays_paused(self):
        state = session()
        state['_reliability_pause'] = {'reason': 'timeout', 'pending': {
            'event_id': 'FAQ_UserQuestion', 'expected_value': 'fictional question',
            'before': {'executed': False, 'value': None}}}
        result = self.check_recovery(state, events(triage=False, executed=True, value='fictional question'))
        self.assertTrue(result['recovery_required'])

    def test_lost_accepted_response_is_restored_only_after_authoritative_read(self):
        state = session()
        expected = {'faq': True, 'status': 'answer', 'response': 'Fictional mapped answer',
                    'prompt': {'id': 'accepted-prompt', 'options': []}}
        state['_reliability_view'] = copy.deepcopy(expected)
        result = self.check_recovery(state, copy.deepcopy(state['simulation_state']))
        self.assertEqual(result['last_response'], expected)
        result['last_response']['response'] = 'client copy'
        self.assertEqual(state['_reliability_view'], expected)

    def test_lost_response_does_not_restore_a_stale_faq_prompt(self):
        state = session()
        state['_reliability_view'] = {'faq': True, 'status': 'answer', 'response': 'Fictional mapped answer',
                                      'prompt': {'id': 'accepted-prompt', 'options': []}}
        result = self.check_recovery(state, events(triage=False))
        self.assertTrue(result['recovery_required'])
        self.assertNotIn('last_response', result)
        self.assertIn('_reliability_pause', state)

    def test_panel_marking_change_does_not_reset_form_or_restore_stale_ticket(self):
        state = session()
        state.update(application_answers=[{'field_id': 'Fictional:Email', 'value': 'demo@example.invalid'}],
                     application_prompt={'ticket': 'accepted-ticket', 'marking': 'old-marking',
                                         'field': {'id': 'Fictional:Next', 'label': 'Fictional question'}})
        before_answers = copy.deepcopy(state['application_answers'])
        with patch.object(repo, 'get_raw_events', return_value=events()), \
                patch('dcrai.application.application_runtime.application_marking', return_value='new-marking'), \
                patch.object(repo, 'execute_raw_event') as execute:
            result = runtime.recover(state, 'panel')
        self.assertTrue(result['recovery_required'])
        self.assertEqual(state['application_answers'], before_answers)
        self.assertEqual(state['application_prompt']['ticket'], 'accepted-ticket')
        self.assertNotIn('session_view', result)
        execute.assert_not_called()

    def test_turn_publishes_reliability_and_accepted_result(self):
        state = session()
        lock = threading.RLock()

        def turn(work, _data):
            work['accepted'] = True
            return {'status': 'answer'}

        result = runtime.run(state, {}, turn, lock=lock)
        self.assertEqual(result['status'], 'answer')
        self.assertTrue(result['reliability'])
        self.assertTrue(state['accepted'])
        self.assertEqual(state['_reliability_view'], {'status': 'answer'})

    def test_same_request_id_returns_copied_result_without_second_execution(self):
        state = session()
        calls = []
        def turn(work, data):
            calls.append(data['message'])
            work['accepted_count'] = work.get('accepted_count', 0) + 1
            return {'faq': True, 'status': 'answer', 'response': 'Fictional answer',
                    'prompt': {'id': 'accepted-prompt', 'options': [{'label': 'Fictional'}]}}
        first = runtime.run(state, {'message': 'Fictional question'}, turn, request_id='logical-request-1')
        duplicate = runtime.run(state, {'message': 'Fictional question'}, turn, request_id='logical-request-1')
        self.assertEqual(calls, ['Fictional question'])
        self.assertEqual(state['accepted_count'], 1)
        self.assertTrue(duplicate['duplicate_request'])
        self.assertEqual(duplicate['response'], first['response'])
        duplicate['prompt']['options'][0]['label'] = 'client mutation'
        self.assertEqual(state['_reliability_requests']['logical-request-1']['result']['prompt']['options'][0]['label'],
                         'Fictional')

    def test_request_id_collision_refuses_different_body_without_overwriting_cache(self):
        state = session()
        calls = []
        def turn(_work, data):
            calls.append(data['message'])
            return {'faq': True, 'status': 'answer', 'response': data['message']}
        runtime.run(state, {'message': 'First fictional question'}, turn, request_id='logical-request-1')
        accepted_cache = copy.deepcopy(state['_reliability_requests']['logical-request-1'])
        collision = runtime.run(state, {'message': 'Different fictional question'}, turn,
                                request_id='logical-request-1')
        self.assertEqual(collision['failure']['code'], 'request_id_conflict')
        self.assertFalse(collision['retryable'])
        self.assertEqual(calls, ['First fictional question'])
        self.assertEqual(state['_reliability_requests']['logical-request-1'], accepted_cache)
        duplicate = runtime.run(state, {'message': 'First fictional question'}, turn,
                                request_id='logical-request-1')
        self.assertTrue(duplicate['duplicate_request'])
        self.assertEqual(len(calls), 1)

    def test_concurrent_duplicate_waits_and_reuses_first_completed_result(self):
        state = session()
        entered, release, duplicate_waiting = threading.Event(), threading.Event(), threading.Event()
        class ObservedLock:
            def __init__(self):
                self.inner = threading.RLock()
                self.monitor = threading.Lock()
                self.calls = 0
            def acquire(self, *, timeout):
                with self.monitor:
                    self.calls += 1
                    if self.calls == 2:
                        duplicate_waiting.set()
                return self.inner.acquire(timeout=timeout)
            def release(self):
                self.inner.release()
        lock = ObservedLock()
        results, errors, calls = [], [], []
        def turn(_work, _data):
            calls.append('executed')
            entered.set()
            if not release.wait(timeout=2):
                raise AssertionError('Test failed to release first request')
            return {'faq': True, 'status': 'answer', 'response': 'Fictional answer'}
        def call():
            try:
                results.append(runtime.run(state, {'message': 'Fictional question'}, turn,
                                           lock=lock, request_id='concurrent-request'))
            except BaseException as error:
                errors.append(error)
        first = threading.Thread(target=call)
        second = threading.Thread(target=call)
        first.start()
        try:
            self.assertTrue(entered.wait(timeout=2))
            second.start()
            self.assertTrue(duplicate_waiting.wait(timeout=2))
        finally:
            release.set()
            first.join(timeout=2)
            if second.ident is not None:
                second.join(timeout=2)
        self.assertFalse(first.is_alive())
        self.assertFalse(second.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(calls, ['executed'])
        self.assertEqual(len(results), 2)
        self.assertEqual(sum(bool(result.get('duplicate_request')) for result in results), 1)

    def test_uncertain_post_failure_is_cached_without_replaying_dcr(self):
        state = session()
        calls = []
        def turn(_work, _data):
            calls.append('sent')
            reliability.current().mark_dcr_write('FAQ_UserQuestion', 'Fictional question',
                                                   before={'executed': False, 'value': None})
            raise reliability.DeadlineExceeded('dcr_write')
        with patch.object(repo, 'execute_raw_event') as execute:
            first = runtime.run(state, {'message': 'Fictional question'}, turn, request_id='uncertain-request')
            duplicate = runtime.run(state, {'message': 'Fictional question'}, turn, request_id='uncertain-request')
        self.assertTrue(first['recovery_required'])
        self.assertTrue(duplicate['recovery_required'])
        self.assertTrue(duplicate['duplicate_request'])
        self.assertEqual(calls, ['sent'])
        self.assertEqual(first['failure'], duplicate['failure'])
        execute.assert_not_called()

    def test_completed_request_cache_keeps_only_latest_32_entries(self):
        state = session()
        calls = []
        def turn(_work, data):
            calls.append(data['number'])
            return {'faq': True, 'status': 'answer', 'response': 'Fictional answer'}
        for number in range(40):
            runtime.run(state, {'number': number}, turn, request_id=f'request-{number}')
            self.assertLessEqual(len(state['_reliability_requests']), 32)
        self.assertEqual(list(state['_reliability_requests']), [f'request-{number}' for number in range(8, 40)])
        duplicate = runtime.run(state, {'number': 39}, turn, request_id='request-39')
        self.assertTrue(duplicate['duplicate_request'])
        self.assertEqual(calls, list(range(40)))
