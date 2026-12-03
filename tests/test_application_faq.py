"""FAQ questions during the application (help panel) on the retrieval graph, against the fake DCR."""
import contextlib
import json
import logging
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import dcrai.application.application_runtime as app
import dcrai.llm.retrieval_llm as llm
import dcrai.chat.retrieval_runtime as rt
from tests.test_retrieval_runtime import FakeDCR, SEL, TurnFake, candidate, clarify, interpret_new_question, patch_tiers, single, transported
from tests.test_conversation_v3 import proposal

QUESTION = 'Will they refuse me without looking at my case?'


class ApplicationFAQTests(unittest.TestCase):
    def setUp(self):
        self.dcr = FakeDCR()
        self.dcr.mock_catalogue(self)
        self.interpreter = patch.object(llm, '_structured', side_effect=lambda *a, **k: k['validator'](proposal())).start()
        # The application session: Form0 open, the email field is the one question on screen.
        self.dcr.events['Form0:Email'].update(included=True, enabled=True)
        self.state = {'graph_id': 1, 'simulation_id': 2}
        patch.object(rt.repo, 'get_raw_events', side_effect=self.dcr.read).start()
        patch.object(rt.repo, 'execute_raw_event', side_effect=self.dcr.execute).start()
        patch.object(llm, 'pick_followup_decisions', return_value=None).start()
        self.tiers, self.relevant = patch_tiers()
        self.addCleanup(patch.stopall)
        self.first = app.start(self.state)

    def ask(self, message=QUESTION):
        return app.ask(self.state, {'message': message})

    @contextlib.contextmanager
    def logged(self):
        """Interaction log in a temp folder; yields lines(*kinds) that reads the events back (also after the block)."""
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        with patch.object(app.ilog, 'DIRECTORY', folder), patch.object(app.ilog, 'ENABLED', True):
            app.ilog.start(self.state, '1', '2', interface='panel')
            self.state['interaction']['shown'] = {}      # what app.start does when the log is already running
            path = Path(folder) / f"{self.state['interaction']['id']}.jsonl"

            def lines(*kinds):
                rows = [json.loads(x) for x in path.read_text(encoding='utf-8').splitlines()]
                return [r for r in rows if not kinds or r['kind'] in kinds]
            yield lines

    def test_starts_on_the_email_field(self):
        self.assertEqual(self.first['field']['id'], 'Form0:Email')

    def test_single_match_is_answered_directly_after_triage_one_and_search(self):
        self.dcr.api = single()
        result = self.ask()
        self.assertTrue(result['answered'])
        self.assertEqual((result['faq_id'], result['faq_question']), ('FAQ_31', single()[0].canonical_question))
        self.assertEqual(result['faq_response'], '<p>Para one.</p><p>Para two.</p>')
        self.assertNotIn('match_id', result)
        self.assertEqual(self.dcr.executed[:3], [('FAQ_Triage', '1'), ('FAQ_UserQuestion', transported(QUESTION)),
                                                 ('FAQ_Answered', f"FAQ_31: {single()[0].canonical_question}")])
        self.interpreter.assert_called_once()

    def test_related_click_confirmation_shows_the_selected_answer_verbatim(self):
        self.dcr.api = single('FAQ_21', 'Question FAQ_21?')
        shown = app.ask(self.state, {'related': 'FAQ_P02'})
        self.assertEqual(shown['status'], 'faq_confirm')
        result = app.confirm(self.state, {'match_id': shown['match_id'], 'candidate_key': 'FAQ_21'})
        self.assertEqual((result['faq_id'], result['faq_response'], result['faq_citation']),
                         ('FAQ_21', '<p>Para one.</p><p>Para two.</p>', '§ 37'))
        self.assertEqual(result['field']['id'], 'Form0:Email')
        self.assertIn(('FAQ_Answered', 'FAQ_21: Question FAQ_21?'), self.dcr.executed)
        self.interpreter.assert_not_called()

    def test_field_answer_still_works_after_a_question(self):
        self.dcr.api = single()
        shown = self.ask()
        done = app.answer(self.state, {'prompt_id': shown['prompt_id'], 'value': 'a@b.dk'})
        self.assertEqual(done['status'], 'complete')

    def test_one_checked_answer_from_candidate_pool_is_shown_directly(self):
        self.dcr.api = clarify()
        self.relevant.side_effect = lambda m, c, **k: ['FAQ_21']
        result = self.ask()
        self.assertTrue(result['answered'])
        self.assertEqual(result['faq_id'], 'FAQ_21')
        self.assertNotIn('match_id', result)
        self.assertIn(('FAQ_Answered', 'FAQ_21: Question FAQ_21?'), self.dcr.executed)

    def test_confirm_yes_answers_and_logs_accepted(self):
        self.dcr.api = [candidate('FAQ_21', 'Question FAQ_21?', 'Answer FAQ_21.')]
        asked = app.ask(self.state, {'related': 'FAQ_P02'})
        with self.logged() as lines:
            result = app.confirm(self.state, {'match_id': asked['match_id'], 'candidate_key': 'FAQ_21'})
        self.assertEqual((result['faq_id'], result['answered']), ('FAQ_21', True))
        self.assertIn(('FAQ_Answered', 'FAQ_21: Question FAQ_21?'), self.dcr.executed)
        reaction = lines('faq_reaction')[0]
        self.assertEqual((reaction['interface'], reaction['outcome'], reaction['next_action'], reaction['faq_id']),
                         ('panel', 'confirm', 'accepted', 'FAQ_21'))

    def test_confirm_no_counts_as_miss_and_logs_rejected(self):
        self.dcr.api = [candidate('FAQ_21', 'Question FAQ_21?', 'Answer FAQ_21.')]
        with self.logged() as lines:
            first = app.ask(self.state, {'related': 'FAQ_P02'})
            self.assertEqual(app.confirm(self.state, {'match_id': first['match_id'],
                                                      'candidate_key': 'none'})['status'], 'faq_none')
            second = app.ask(self.state, {'related': 'FAQ_P02'})
            result = app.confirm(self.state, {'match_id': second['match_id'], 'candidate_key': 'none'})
        self.assertNotIn('handover', result)      # this graph has no Help_Escalate event
        self.assertTrue(self.state['outcome']['handover_shown'])     # the second miss reached the limit
        self.assertEqual([r['next_action'] for r in lines('faq_reaction')], ['rejected', 'rejected'])
        self.assertNotIn('FAQ_Answered', [e for e, _ in self.dcr.executed])

    def test_panel_logs_outcome_and_reaction_without_text(self):
        self.dcr.api = [candidate('FAQ_21', 'Question FAQ_21?', 'Answer FAQ_21.')]
        with self.logged() as lines:
            asked = app.ask(self.state, {'related': 'FAQ_P02'})
            app.confirm(self.state, {'match_id': asked['match_id'], 'candidate_key': 'FAQ_21'})
        outcome, reaction = lines('faq_outcome')[0], lines('faq_reaction')[0]
        self.assertEqual((outcome['interface'], outcome['outcome'], outcome['outcome_row'], outcome['via']),
                         ('panel', 'confirm', 6, 'related'))
        self.assertEqual(outcome['faq_ids'], ['FAQ_21'])
        self.assertEqual(reaction['turn'], outcome['turn'])      # the turn of the prompt, not of the reply
        raw = '\n'.join(json.dumps(r) for r in lines('faq_outcome', 'faq_reaction'))
        for text in (QUESTION, 'Question FAQ_21?', 'Answer FAQ_21'):
            self.assertNotIn(text, raw)

    def test_related_click_that_brings_back_a_different_faq_is_confirmed(self):
        self.dcr.api = single('FAQ_31', 'Other question?')
        result = app.ask(self.state, {'related': 'FAQ_P02'})
        self.assertEqual(result['status'], 'faq_confirm')
        self.assertNotIn('answered', result)

    def test_related_only_single_match_returns_faq_related(self):
        self.dcr.api = single()
        self.tiers.side_effect = lambda m, c, **k: {'answers': [], 'related': ['FAQ_31']}
        result = self.ask()
        self.assertEqual(result['status'], 'faq_related')
        self.assertIs(result['related'], True)
        self.assertEqual(result['response'], 'No FAQ answers exactly this. This one is on the same topic and may help:')
        self.assertEqual([c['candidate_key'] for c in result['candidates']], ['FAQ_31'])
        self.assertNotIn('answered', result)
        self.assertNotIn('FAQ_Answered', [e for e, _ in self.dcr.executed])
        chosen = app.confirm(self.state, {'match_id': result['match_id'], 'candidate_key': 'FAQ_31'})
        self.assertEqual((chosen['faq_id'], chosen['answered']), ('FAQ_31', True))

    def test_relevance_unavailable_never_answers_in_the_panel(self):
        self.dcr.api = single()
        self.tiers.side_effect = llm.LLMError('down')
        result = self.ask()
        self.assertEqual(result['status'], 'faq_unavailable')
        self.assertNotIn('answered', result)

    def test_related_offer_of_several_uses_the_plural_text(self):
        self.dcr.api = clarify()
        self.tiers.side_effect = lambda m, c, **k: {'answers': [], 'related': ['FAQ_11', 'FAQ_21']}
        result = self.ask()
        self.assertEqual((result['status'], result['response']),
                         ('faq_related', 'No FAQ answers exactly this. These are on the same topic and may help:'))
        self.assertEqual([c['candidate_key'] for c in result['candidates']], ['FAQ_11', 'FAQ_21'])

    def test_several_matches_offer_a_choice(self):
        self.dcr.api = clarify()
        result = self.ask()
        self.assertEqual(result['status'], 'faq_clarify')
        self.assertEqual([c['candidate_key'] for c in result['candidates']], ['FAQ_11', 'FAQ_21', 'FAQ_99'])

    def test_relevance_check_can_empty_the_result(self):
        self.dcr.api = clarify()
        self.relevant.side_effect = lambda m, c, **k: []
        result = self.ask()
        self.assertEqual(result['status'], 'faq_no_match')
        self.assertEqual(result['response'], 'No FAQ fits.')

    def test_no_match_text_comes_from_dcr(self):
        self.dcr.api = []
        result = self.ask()
        self.assertEqual((result['status'], result['response']), ('faq_no_match', 'No FAQ fits.'))

    def test_search_down_is_reported_and_field_stays(self):
        self.dcr.api = None
        result = self.ask()
        self.assertEqual((result['status'], result['response']), ('faq_unavailable', 'Search down.'))
        self.assertEqual(self.state['application_prompt']['field']['id'], 'Form0:Email')

    def test_application_marking_change_is_refused(self):
        self.dcr.api = single()
        original = self.dcr.execute

        def leaky(state, eid, value, comment='', role=None):
            done = original(state, eid, value, comment, role)
            if eid == 'FAQ_UserQuestion':
                self.dcr.events['Form0:Email']['value'] = 'changed'
            return done
        rt.repo.execute_raw_event.side_effect = leaky
        with self.assertRaises(app.ApplicationError):
            self.ask()

    def test_graph_without_retrieval_is_refused(self):
        del self.dcr.events['FAQ_UserQuestion']
        with self.assertRaises(app.ApplicationError):
            self.ask()

    def test_stale_or_unknown_choice_is_refused(self):
        self.dcr.api = clarify()
        asked = self.ask()
        with self.assertRaises(app.ApplicationError):
            app.confirm(self.state, {'match_id': 'old', 'candidate_key': 'FAQ_11'})
        with self.assertRaises(app.ApplicationError):
            app.confirm(self.state, {'match_id': asked['match_id'], 'candidate_key': 'FAQ_00'})

    def test_question_and_answer_text_are_never_logged(self):
        self.dcr.api = single()
        with self.assertLogs(level=logging.DEBUG) as logs:
            self.ask()
        joined = '\n'.join(logs.output)
        self.assertNotIn(QUESTION, joined)
        self.assertNotIn('Para one', joined)

    def test_message_length_is_bounded(self):
        for bad in ('', '   ', 'x' * 2001, None):
            with self.assertRaises(app.ApplicationError):
                app.ask(self.state, {'message': bad})


if __name__ == '__main__':
    unittest.main()


class HelpPanelContextTests(unittest.TestCase):
    """Field card, click-scoped search, gated rewrite and handover (graph with field help and Help_* events)."""

    def setUp(self):
        from tests.test_retrieval_runtime import ev
        self.dcr = FakeDCR()
        self.dcr.mock_catalogue(self)
        self.interpreter = patch.object(llm, '_structured', side_effect=lambda *a, **k: k['validator'](proposal())).start()
        self.dcr.events['Form0:Email'].update(
            included=True, enabled=True, label='Your email?',
            tags='ApplicationField,Topic:applying_decisions_and_help,HelpFAQ:FAQ_P02,HelpFAQ:FAQ_P07',
            description='<p>Use a fictional address.</p>')
        self.dcr.events['Help_Escalate'] = ev('Help_Escalate', dtype='choice', tags='FAQEscalation',
                                              choice='Asked (1), Misses (2), Deadline (3), Distress (4)')
        self.dcr.events['Help_Handover'] = ev('Help_Handover', tags='FAQHandover',
                                              description='<p>Use the contact options on SU.dk.</p>')
        original = self.dcr.execute

        def execute(state, eid, value, comment='', role=None):
            done = original(state, eid, value, comment, role)
            if done and eid == 'Help_Escalate':
                self.dcr.events['Help_Handover']['pending'] = True
            return done
        self.state = {'graph_id': 1, 'simulation_id': 2}
        patch.object(rt.repo, 'get_raw_events', side_effect=self.dcr.read).start()
        patch.object(rt.repo, 'execute_raw_event', side_effect=execute).start()
        patch.object(llm, 'pick_followup_decisions', return_value=None).start()
        _, self.relevant = patch_tiers()
        self.addCleanup(patch.stopall)
        self.first = app.start(self.state)
        self.dcr.api = single()

    def searched(self):
        from faq_search.contract import decode_query
        return [decode_query(v)[0] for eid, v in self.dcr.executed if eid == 'FAQ_UserQuestion']

    def escalations(self):
        return [v for eid, v in self.dcr.executed if eid == 'Help_Escalate']

    def test_field_carries_its_help_card_from_dcr(self):
        card = self.first['field']['help']
        self.assertEqual(card['html'], '<p>Use a fictional address.</p>')
        self.assertEqual(card['topic'], 'applying_decisions_and_help')
        self.assertEqual([r['id'] for r in card['related']], ['FAQ_P02', 'FAQ_P07'])
        self.assertTrue(all(r['question'] for r in card['related']))

    def test_field_scope_runs_one_search_with_current_field_context(self):
        result = app.ask(self.state, {'message': 'what do I put here?', 'scope': 'field'})
        self.assertEqual(self.searched(), ['what do I put here?'])
        self.assertNotIn('searched_for', result)
        self.assertEqual(result['faq_id'], 'FAQ_31')
        payload = self.interpreter.call_args.args[2]['context']
        self.assertEqual(payload['field']['question'], 'Your email?')
        self.assertEqual(payload['field']['help'], 'Use a fictional address.')

    def test_field_scope_keeps_the_typed_search_when_a_linked_faq_comes_back(self):
        self.dcr.api = single('FAQ_P02', 'How can I follow my case?')
        result = app.ask(self.state, {'message': 'will you write to me here?', 'scope': 'field'})
        self.assertEqual(self.searched(), ['will you write to me here?'])
        self.assertNotIn('searched_for', result)
        self.assertEqual(result['faq_id'], 'FAQ_P02')

    def test_unknown_scope_is_refused(self):
        with self.assertRaises(app.ApplicationError):
            app.ask(self.state, {'message': 'x?', 'scope': 'faq', 'faq_id': 'FAQ_21'})

    def test_related_click_searches_the_title_as_is_and_answers_it_directly(self):
        self.dcr.api = clarify()
        self.dcr.api[1] = candidate('FAQ_P02', app.faq_titles()['FAQ_P02'], 'A fictional answer.')
        result = app.ask(self.state, {'related': 'FAQ_P02'})
        self.assertEqual(self.searched(), [app.faq_titles()['FAQ_P02']])
        self.interpreter.assert_not_called()
        self.assertNotIn('searched_for', result)
        self.assertEqual((result['faq_id'], result['answered']), ('FAQ_P02', True))
        with self.assertRaises(app.ApplicationError):
            app.ask(self.state, {'related': 'FAQ_00'})

    def test_person_request_hands_over_without_searching(self):
        self.interpret_as(intent='handover_request', search_behavior='no_search', resolved_question=None)
        result = app.ask(self.state, {'message': 'Can I talk to a real person please'})
        self.assertEqual(result['status'], 'handover')
        self.assertEqual(result['handover'], {'reason': 1, 'html': '<p>Use the contact options on SU.dk.</p>'})
        self.assertEqual(self.searched(), [])
        self.assertEqual(self.escalations(), ['1'])

    def test_two_misses_hand_over_and_an_answer_resets_the_count(self):
        self.dcr.api = []
        self.assertNotIn('handover', app.ask(self.state, {'message': 'xyz?'}))
        self.assertEqual(app.ask(self.state, {'message': 'abc?'})['handover']['reason'], 2)
        self.dcr.api = single()
        app.ask(self.state, {'message': 'refused?'})
        self.assertEqual(self.state['outcome'], dict(clarified=0, misses=0, handover_shown=True))

    def test_none_of_these_counts_as_a_miss(self):
        self.dcr.api = clarify()
        asked = app.ask(self.state, {'message': 'q1?'})
        self.assertEqual(app.confirm(self.state, {'match_id': asked['match_id'], 'candidate_key': 'none'})['status'],
                         'faq_none')
        asked = app.ask(self.state, {'message': 'q2?'})
        second = app.confirm(self.state, {'match_id': asked['match_id'], 'candidate_key': 'none'})
        self.assertEqual(second['handover']['reason'], 2)

    def test_unreadable_answer_twice_hands_over(self):
        issued = self.state['application_prompt']
        issued['field'] = dict(issued['field'], type='int')
        with patch.object(app.openchat, 'interpret', return_value=(False, None, 'Not a number.')):
            for n in range(2):
                result = app.interpret(self.state, {'prompt_id': issued['ticket'], 'message': 'lots'})
        self.assertEqual(result['handover']['reason'], 2)

    def test_handover_leaves_the_application_alone_and_button_always_works(self):
        before = app.application_marking(self.dcr.read(self.state))
        self.assertTrue(app.escalate(self.state, 1, 'button'))
        self.assertTrue(app.escalate(self.state, 1, 'button'))
        self.assertEqual(app.application_marking(self.dcr.read(self.state)), before)
        self.assertEqual(self.escalations(), ['1', '1'])

    def interpret_as(self, **overrides):
        self.interpreter.side_effect = lambda *a, **k: k['validator'](proposal(**overrides))

    def test_unrelated_message_does_not_trigger_field_search(self):
        self.interpret_as(scope='out_of_scope', search_behavior='no_search', resolved_question=None)
        result = app.ask(self.state, {'message': 'is it going to rain tomorrow?', 'scope': 'field'})
        self.assertEqual(self.searched(), [])
        self.assertEqual((result['status'], result['response']), ('faq_out_of_scope', 'Outside scope.'))
        self.assertNotIn('searched_for', result)

    def test_context_dependent_message_searches_and_checks_the_resolved_question(self):
        self.interpret_as(search_behavior='search_resolved', resolved_question='Which email address should I give?')
        result = app.ask(self.state, {'message': 'would the hours matter here?', 'scope': 'field'})
        self.assertEqual(self.searched(), ['Which email address should I give?'])
        self.assertEqual(self.relevant.call_args.args[0], 'Which email address should I give?')
        self.assertEqual(result['searched_for'], 'Which email address should I give?')
        self.assertIn('would the hours matter here?', self.dcr.comments['FAQ_UserQuestion'])


class ComposedEvalDataTests(unittest.TestCase):
    """The eval file stays consistent with the FAQ records and the graph (no model needed)."""

    def test_cases_reference_existing_fields_and_faqs(self):
        import json
        from pathlib import Path
        from evals.support.eval_composed import compose, field_labels, field_links
        root = Path(__file__).resolve().parent.parent
        cases = json.loads((root / 'evals/cases/eval_composed_queries.json').read_text())['queries']
        titles, labels, links = app.faq_titles(), field_labels(), field_links()
        self.assertEqual(len({c['id'] for c in cases}), len(cases))
        for c in cases:
            with self.subTest(c['id']):
                self.assertEqual(c['scope'], 'field')
                self.assertIn(c['target'], labels)
                self.assertTrue(links.get(c['target']), 'field has linked FAQs in the graph')
                self.assertTrue(set(c['expected']) <= set(titles))
                self.assertEqual(compose(c, labels), f"{labels[c['target']]} {c['message']}")


class EvalPolicyTests(unittest.TestCase):
    """Reproduce the historical composed-query experiment scoring without a model."""

    def setUp(self):
        from types import SimpleNamespace
        from evals.support.calibrate_thresholds import decide
        from evals.support import eval_composed as ev
        self.ev, self.decide = ev, decide
        self.settings = SimpleNamespace(single=0.8, minimum=0.5, margin=0.12, maximum=3)
        self.case = dict(scope='field', target='F', message='what is this?', expected=['FAQ_36'])

    def run_case(self, typed, composed):
        retrieve = lambda q: typed if q == self.case['message'] else composed
        return self.ev.run_case(self.case, retrieve, {'F': 'Label?'}, {'F': ['FAQ_36', 'FAQ_37']},
                                self.settings, self.decide)

    def test_app_keeps_the_typed_search_when_a_linked_faq_is_shown(self):
        r = self.run_case(typed=[['FAQ_37', 0.6], ['FAQ_02', 0.55]], composed=[['FAQ_36', 0.76]])
        self.assertEqual(r['note'], '')
        self.assertEqual(r['app'][0], ('clarify_match', ['FAQ_37', 'FAQ_02']))

    def test_app_uses_the_composed_search_when_no_linked_faq_is_shown(self):
        r = self.run_case(typed=[['FAQ_02', 0.58], ['FAQ_01', 0.55]], composed=[['FAQ_36', 0.76], ['FAQ_37', 0.7]])
        self.assertEqual(r['note'], 'composed')
        self.assertTrue(self.ev.score(*r['app'][0], self.case['expected'])['top1'])

    def test_scores(self):
        self.assertEqual(self.ev.score('single_match', ['X'], ['Y']),
                         dict(hit=False, top1=False, single_wrong=True, none=False))
        self.assertEqual(self.ev.score('clarify_match', ['X', 'Y'], ['Y']),
                         dict(hit=True, top1=False, single_wrong=False, none=False))


class PanelFake(TurnFake):
    """The panel's graph after spec 03: Help_* search events, Session_Panel, TurnOutcome and the handover events on top
    of the chat fake (TurnFake) from test_retrieval_runtime."""

    def __init__(self, **kwargs):
        from tests.test_retrieval_runtime import ev
        super().__init__(**kwargs)
        self.events['Form0:Email'].update(included=True, enabled=True, label='Your email?',
                                          tags='ApplicationField,HelpFAQ:FAQ_P02')
        self.events.pop('Session_Chat', None)
        self.events['Session_Panel'] = ev('Session_Panel')
        self.events['Help_UserQuestion'] = ev('Help_UserQuestion', dtype='text', tags='FAQRetrieval', included=False)
        self.events['Help_RetrievalOk'] = ev('Help_RetrievalOk', roles='System', dtype='text', tags='FAQRetrieval')
        self.events['Help_RetrievalUnavailable'] = ev('Help_RetrievalUnavailable', tags='FAQAnswer,FAQRetrieval',
                                                      description='<p>Search down.</p>')

    def execute(self, state, eid, value, comment='', role=None):
        done = super().execute(state, eid, value, comment, role)
        if done and eid == 'FAQ_Triage':
            self.events['Help_UserQuestion'].update(included=value == '1', enabled=value == '1')
        return done


class PanelOutcomeTests(unittest.TestCase):
    """Spec 03 section 5.5, panel rows. Fake DCR with TurnOutcome and the Help_* events; no model, no network."""

    def build(self, **kwargs):
        self.dcr = PanelFake(**kwargs)
        self.dcr.mock_catalogue(self)
        self.state = {'graph_id': 1, 'simulation_id': 2}
        patch.object(rt.repo, 'get_raw_events', side_effect=self.dcr.read).start()
        patch.object(rt.repo, 'execute_raw_event', side_effect=self.dcr.execute).start()
        _, self.relevant = patch_tiers()
        self.interpreter = patch.object(rt.cv3, 'interpret', side_effect=interpret_new_question).start()
        self.pick = patch.object(llm, 'pick_followup_decisions', return_value=None).start()
        self.addCleanup(patch.stopall)
        self.first = app.start(self.state)
        self.dcr.api = single()

    def setUp(self):
        self.build()

    def ask(self, message='refused without assessment?', **extra):
        return app.ask(self.state, dict(message=message, **extra))

    def names(self, eid=None):
        return self.dcr.names(eid)

    def test_start_executes_session_panel(self):
        self.assertEqual(self.names('Session_Panel'), ['Session_Panel'])
        self.assertTrue(self.state['panel_search'])
        self.assertEqual(self.state['outcome'], dict(clarified=0, misses=0, handover_shown=False))

    def test_start_without_session_event_executes_nothing(self):
        patch.stopall()
        self.dcr = None
        self.build()
        self.dcr.events.pop('Session_Panel')
        state = {'graph_id': 1, 'simulation_id': 2}
        before = len(self.dcr.executed)
        app.start(state)
        self.assertEqual(self.names('Session_Panel'), ['Session_Panel'])      # only the one from build()
        self.assertEqual(len(self.dcr.executed), before)

    def test_panel_uses_help_search_events(self):
        result = self.ask()
        self.assertTrue(result['answered'])
        self.assertIn('Help_UserQuestion', self.names())
        self.assertNotIn('FAQ_UserQuestion', self.names())

    def interpret_as(self, **overrides):
        self.interpreter.side_effect = lambda *args, **kwargs: interpret_new_question(*args, **kwargs, **overrides)

    def test_unscoped_message_is_interpreted_once_and_admitted_through_dcr(self):
        self.ask()
        self.interpreter.assert_called_once()
        self.assertIn(('FAQ_Triage', '1'), self.dcr.executed)
        self.assertEqual(self.dcr.comments['FAQ_Triage'], 'conversation.v3 validated interpretation')

    def test_out_of_scope_returns_faq_out_of_scope(self):
        self.interpret_as(scope='out_of_scope', search_behavior='no_search')
        result = self.ask('what is the weather?')
        self.assertEqual((result['status'], result['response']), ('faq_out_of_scope', 'Outside scope.'))
        self.assertIn(('FAQ_Triage', '5'), self.dcr.executed)
        self.assertNotIn('Help_UserQuestion', self.names())
        self.assertIn(('TurnOutcome', 'out_of_scope'), self.dcr.executed)
        self.assertEqual(self.names('FAQ_OutOfScope'), ['FAQ_OutOfScope'])
        self.assertEqual(self.state['application_prompt']['field']['id'], 'Form0:Email')   # the form is untouched

    def test_related_click_skips_interpretation_and_field_questions_use_it(self):
        self.ask(related='FAQ_31')
        self.interpreter.assert_not_called()
        self.ask('what do I put here?', scope='field')
        self.interpreter.assert_called_once()
        self.assertEqual([v for e, v in self.dcr.executed if e == 'FAQ_Triage'], ['1', '1'])

    def test_related_click_answers_without_the_table(self):
        result = self.ask(related='FAQ_31')
        self.assertTrue(result['answered'])
        self.assertNotIn('TurnOutcome', self.names())

    def test_uncertain_interpretation_clarifies_without_searching(self):
        self.interpret_as(scope='uncertain', search_behavior='clarify', clarification='Which document?')
        result = self.ask()
        self.assertEqual((result['status'], result['response']), ('faq_none', 'Which document?'))
        self.assertIn(('FAQ_Triage', '2'), self.dcr.executed)
        self.assertNotIn('Help_UserQuestion', self.names())

    def test_unavailable_interpretation_leaves_the_application_unchanged(self):
        self.interpreter.side_effect = None
        self.interpreter.return_value = {'unavailable': True}
        result = self.ask()
        self.assertEqual(result['status'], 'faq_unavailable')
        self.assertEqual(result['field']['id'], 'Form0:Email')
        self.assertNotIn('FAQ_Triage', self.names())
        self.assertNotIn('Help_UserQuestion', self.names())

    def test_panel_fires_determination_after_answer(self):
        result = self.ask()
        self.assertEqual(result['prompt']['kind'], 'determination')
        self.assertEqual(result['prompt']['text'], 'Ask Det31?')
        self.assertIn((SEL, '3'), self.dcr.executed)
        self.assertEqual(result['field']['id'], 'Form0:Email')

    def test_determination_endpoint_leaves_application_unchanged(self):
        from flask import Flask
        shown = self.ask()
        store = {'sid': self.state}
        flask_app = Flask('t')
        app.install(flask_app, store, lambda: {})
        before = app.application_marking(app.fetch(self.state))
        response = flask_app.test_client().post('/application/determination', headers={'X-Session-ID': 'sid', 'X-Conversation-Request-ID': 'det-1'},
                                                json={'retrieval_prompt_id': shown['prompt']['id'], 'value': 'true'})
        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertEqual((body['status'], body['outcomes'], body['answered']['value']),
                         ('determination_result', ['<p>Det31 yes.</p>'], 'Yes'))
        self.assertIn(('Det31_Yes', ''), self.dcr.executed)
        self.assertEqual(app.application_marking(app.fetch(self.state)), before)
        again = flask_app.test_client().post('/application/determination', headers={'X-Session-ID': 'sid', 'X-Conversation-Request-ID': 'det-2'},
                                             json={'retrieval_prompt_id': shown['prompt']['id'], 'value': 'true'})
        self.assertEqual(again.status_code, 400)     # the prompt was consumed

    def test_determination_rejects_an_unknown_value_and_a_stale_prompt(self):
        shown = self.ask()
        with self.assertRaises(app.ApplicationError):
            app.determination(self.state, {'retrieval_prompt_id': shown['prompt']['id'], 'value': 'maybe'})
        with self.assertRaises(app.ApplicationError):
            app.determination(self.state, {'retrieval_prompt_id': 'stale', 'value': 'true'})

    def test_a_new_question_drops_an_open_followup(self):
        shown = self.ask()
        self.ask('another question?', scope='field')
        with self.assertRaises(app.ApplicationError):
            app.determination(self.state, {'retrieval_prompt_id': shown['prompt']['id'], 'value': 'true'})

    def test_misses_use_outcome_counters(self):
        self.dcr.api = []
        first = self.ask('xyz?')
        self.assertEqual(first['status'], 'faq_no_match')
        self.assertNotIn('handover', first)
        self.assertEqual(self.state['outcome']['misses'], 1)
        second = self.ask('abc?')
        self.assertEqual(second['handover']['reason'], 2)
        self.assertEqual(second['response'], 'No FAQ fits.')
        self.assertNotIn('handover', self.ask('def?'))          # once per session
        self.assertEqual(self.names('Help_Escalate'), ['Help_Escalate'])
        self.dcr.api = single()
        self.ask('refused?')
        self.assertEqual(self.state['outcome']['misses'], 0)
        self.assertEqual(self.dcr.events['Help_Handover']['pending'], False)

    def test_person_request_is_settled_as_handover_reason_1(self):
        self.interpret_as(intent='handover_request', search_behavior='no_search', resolved_question=None)
        result = self.ask('I want to talk to a person')
        self.assertEqual((result['status'], result['handover']['reason']), ('handover', 1))
        self.assertIn(('TurnOutcome', 'handover'), self.dcr.executed)
        self.assertNotIn('Help_UserQuestion', self.names())

    def test_second_list_after_clarify_is_row_8_with_the_clarify_text(self):
        self.dcr.api = clarify()
        self.relevant.side_effect = lambda m, c, **k: ['FAQ_11', 'FAQ_21']
        first = self.ask('medical docs?')
        second = self.ask('medical docs again?')
        self.assertEqual((first['status'], second['status']), ('faq_clarify', 'faq_clarify'))
        self.assertEqual([v for e, v in self.dcr.executed if e == 'TurnOutcome'], ['clarify', 'offer'])

    def test_confirm_text_comes_from_dcr_event(self):
        self.dcr.api = single('FAQ_21', 'Question FAQ_21?')
        self.assertEqual(self.ask(related='FAQ_P02')['response'], 'Confirm text from DCR.')

    def test_confirm_text_falls_back_to_the_host_string(self):
        patch.stopall()
        self.build(turn_outcome=False)
        self.dcr.api = single('FAQ_21', 'Question FAQ_21?')
        self.assertEqual(self.ask(related='FAQ_P02')['response'], 'Is this what you are asking?')
        self.assertNotIn('TurnOutcome', self.names())
