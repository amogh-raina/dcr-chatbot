"""Retrieval chat flow against a fake DCR (Clean retrieval graph shape) and a fake LLM."""
import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import dcrai.llm.retrieval_llm as llm
import dcrai.chat.retrieval_runtime as rt
from dcrai import paths, registry
from dcrai.chat import outcome as oc, outcome_runtime as ort
from dcrai.dcr.choices import StateError
from faq_search import contract

SEL = 'FAQ_DeterminationSelector'
ITEMS = [("Can I get handicaptillæg if I'm not a Danish citizen?", '1'),
         ('How long does a condition need to have lasted before it counts as permanent?', '2'),
         ('When will my application be refused outright, without the Agency assessing the substance of my case?', '3'),
         ('What if I miss the 4-week deadline for appealing?', '4')]
DETS = {'1': 'Det05b', '2': 'Det09', '3': 'Det31', '4': 'Det42'}


def ev(eid, roles='Chatbot', dtype='label', tags='', included=True, description='', label=None, choice=''):
    return dict(id=eid, roles=roles, dataType=dtype, tags=tags, included=included, enabled=included,
                pending=False, executed=None, value='', label=label or eid, description=description,
                choiceValues=choice, sequence=0)


class FakeDCR:
    def __init__(self):
        e = [ev('FAQ_UserQuestion', dtype='text', tags='FAQRetrieval', included=False),
             ev('FAQ_Triage', dtype='choice', tags='FAQTriage', description='<p>Triage policy text.</p>',
                choice='New question (1), Reply (2), End (4), Out of scope (5)'),
             ev('FAQ_Answered', dtype='text', tags='FAQContext'),
             ev('FAQ_Retrieve', roles='Robot', dtype='text', tags='FAQRetrieval'),
             ev('FAQ_RetrievalOk', roles='System', dtype='text', tags='FAQRetrieval'),
             ev('FAQ_RetrievalUnavailable', tags='FAQAnswer,FAQRetrieval', description='<p>Search down.</p>'),
             ev(SEL, dtype='choice', tags='GlobalInterpreter',
                choice=', '.join(f'{label} ({value})' for label, value in ITEMS)),
             ev('FAQ_Scope', tags='FAQScope', description='<p>I answer handicaptillæg questions.</p>'),
             ev('FAQ_OutOfScope', tags='FAQOutOfScope', description='<p>Outside scope.</p>'),
             ev('FAQ_NoMatch', tags='FAQNoMatch', description='<p>No FAQ fits.</p>'),
             ev('FAQ_Goodbye', tags='FAQGoodbye', description='<p>Goodbye.</p>'),
             ev('Form0:Email', roles='', dtype='email', included=False, label='Your email?'),
             ev('Form0:Complete', roles='', tags='ApplicationComplete', included=False, label='Sent.')]
        for n, (prefix) in enumerate(DETS.values(), start=1):
            e.append(dict(ev(f'{prefix}_Ask', dtype='choice', tags='FAQDetermination', included=False,
                             label=f'Ask {prefix}?', choice='Yes (true), No (false)'), sequence=100 + n))
            e.append(ev(f'{prefix}_Yes', tags='FAQAnswer,DeterminationResult', description=f'<p>{prefix} yes.</p>'))
            e.append(ev(f'{prefix}_No', tags='FAQAnswer,DeterminationResult', description=f'<p>{prefix} no.</p>'))
        self.events = {x['id']: x for x in e}
        self.api = None
        self.catalogue = {}
        self.executed = []
        self.comments = {}

    def read(self, state):
        payload = {'events': copy.deepcopy(list(self.events.values()))}
        rt.repo._remember_roles(state, payload)
        return payload

    def drop_triage(self):
        del self.events['FAQ_Triage']
        self.events['FAQ_UserQuestion'].update(included=True, enabled=True)

    def execute(self, state, eid, value, comment='', role=None):
        e = self.events[eid]
        if not e['enabled']:
            return False
        self.executed.append((eid, value))
        self.comments[eid] = comment
        self.clock = getattr(self, 'clock', 0) + 1
        e.update(executed=f't{self.clock:04d}', pending=False, value=value)
        if eid == 'FAQ_Triage':
            self.events['FAQ_UserQuestion'].update(included=value == '1', enabled=value == '1')
            if value == '5':
                self.events['FAQ_OutOfScope']['pending'] = True
            if value == '4':
                self.events['FAQ_Goodbye']['pending'] = True
        elif eid in ('FAQ_UserQuestion', 'Help_UserQuestion'):
            prefix = eid.split('_')[0]
            failed = self.events[f'{prefix}_RetrievalUnavailable']
            if self.api is None:
                failed['pending'] = True
            else:
                _, count = contract.decode_query(value)
                payload = self.compact_result(count)
                self.events[f'{prefix}_RetrievalOk'].update(executed='now', value=json.dumps(json.dumps(payload)))
        elif eid == SEL:
            for v, prefix in DETS.items():
                ask = self.events[f'{prefix}_Ask']
                on = value == v
                ask.update(included=on, enabled=on, pending=on)
        elif eid == 'Form0:Email':
            self.events['Form0:Complete'].update(included=True, enabled=True, pending=True)
        elif eid.endswith('_Ask'):
            prefix = eid[:-4]
            self.events[f'{prefix}_Yes' if value == 'true' else f'{prefix}_No']['pending'] = True
        return True

    def mock_catalogue(self, case):
        patcher = patch.object(contract, 'load_catalogue', side_effect=lambda *_a, **_k:
                               (contract.catalogue_version(self.catalogue), self.catalogue))
        patcher.start()
        case.addCleanup(patcher.stop)

    def compact_result(self, count):
        self.catalogue = {item.id: dict(id=item.id, canonical_question=item.canonical_question,
                                       answer_text=item.answer_text, citation=item.citation) for item in self.api}
        metadata = json.loads((paths.FAQ_DATA / 'faq_embeddings_meta.json').read_text(encoding='utf-8'))
        return contract.build_candidates(self.api, self.catalogue, metadata, count)


def interpret_new_question(state, payload, message, prompt=None, field_context=None, **overrides):
    """Isolate routing tests from the separately tested interpreter."""
    interpretation = dict(intent='new_question', scope='in_scope', search_behavior='search_original',
                          resolved_question=message, prompt_reply_value=None)
    interpretation.update(overrides)
    return interpretation


def patch_tiers():
    answers = Mock(side_effect=lambda _m, candidates: [item['id'] for item in candidates])
    tiers = patch.object(llm, 'relevance_tiers', side_effect=lambda m, c, **k:
                         {'answers': answers(m, c), 'related': []}).start()
    return tiers, answers


def candidate(fid, question, answer, citation='Fictional source', score=0.8):
    return SimpleNamespace(id=fid, canonical_question=question, answer_text=answer, citation=citation, score=score)


def single(fid='FAQ_31', question=ITEMS[2][0], score=0.8):
    return [candidate(fid, question, 'Para one.\n\nPara two.', '§ 37', score)]


def clarify(scores=(0.8, 0.7, 0.6)):
    return [candidate(fid, f'Question {fid}?', f'Answer {fid}.', score=score)
            for fid, score in zip(('FAQ_11', 'FAQ_21', 'FAQ_99'), scores)]


def transported(question):
    return contract.encode_query(question, registry.get('FAQ_INTERNAL_CANDIDATES'))


class RetrievalRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.dcr = FakeDCR()
        self.dcr.mock_catalogue(self)
        self.interpreter = patch.object(rt.cv3, 'interpret', side_effect=interpret_new_question).start()
        self.state = {'graph_id': 1, 'simulation_id': 2}
        patch.object(rt.repo, 'get_raw_events', side_effect=self.dcr.read).start()
        patch.object(rt.repo, 'execute_raw_event', side_effect=self.dcr.execute).start()
        self.tiers, self.relevant = patch_tiers()
        self.addCleanup(patch.stopall)
        self.welcome = rt.initialize(self.state, self.dcr.read(self.state))

    def interpret_as(self, **overrides):
        self.interpreter.side_effect = lambda *args, **kwargs: interpret_new_question(*args, **kwargs, **overrides)

    def send(self, **data):
        return rt.handle(self.state, data)

    def reply(self, result, value):
        return self.send(action='reply', retrieval_prompt_id=result['prompt']['id'], value=value)

    def test_welcome_reads_scope_from_dcr(self):
        self.assertTrue(rt.is_retrieval(self.dcr.read(self.state)))
        self.assertEqual(self.welcome['status'], 'welcome')
        self.assertIn('handicaptillæg', self.welcome['response'])
        self.assertTrue(self.state['retrieval_mode'] and self.state['faq_mode'])

    def test_out_of_scope_never_reaches_the_robot(self):
        self.interpret_as(scope='out_of_scope', search_behavior='no_search')
        result = self.send(message='What is the weather?')
        self.assertEqual(result['status'], 'out_of_scope')
        self.assertIn('Outside scope', result['response'])
        self.assertIn(('FAQ_Triage', '5'), self.dcr.executed)
        self.assertEqual(self.dcr.comments['FAQ_Triage'], 'conversation.v3 validated interpretation')
        self.assertNotIn('FAQ_UserQuestion', [e for e, _ in self.dcr.executed])
        self.assertFalse(self.dcr.events['FAQ_UserQuestion']['included'])  # DCR gate
        self.assertIn('FAQ_OutOfScope', [e for e, _ in self.dcr.executed])
    def test_single_checked_answer_is_recorded_and_shown_directly(self):
        self.dcr.api = single()
        answer = self.send(message='refused without assessment?')
        self.assertEqual(answer['status'], 'answer')
        self.assertEqual(answer['answer']['question'], ITEMS[2][0])
        self.assertEqual(answer['answer']['faq_id'], 'FAQ_31')
        self.assertEqual(answer['answer']['html'], '<p>Para one.</p><p>Para two.</p>')
        self.assertIn(('FAQ_Answered', f'FAQ_31: {ITEMS[2][0]}'), self.dcr.executed)
        self.assertNotIn(SEL, [eid for eid, _ in self.dcr.executed])
        self.assertNotIn('prompt', answer)

    def test_candidate_options_follow_checked_order(self):
        self.dcr.api = clarify()
        self.relevant.side_effect = lambda m, c, **k: ['FAQ_21', 'FAQ_11']
        options = self.send(message='medical docs')
        self.assertEqual(options['status'], 'options')
        self.assertEqual([o['value'] for o in options['prompt']['options']], ['FAQ_21', 'FAQ_11', 'none'])
        answer = self.reply(options, 'FAQ_21')
        self.assertEqual(answer['answer']['html'], '<p>Answer FAQ_21.</p>')
        self.assertNotIn(SEL, [e for e, _ in self.dcr.executed])
        self.assertNotIn('actions', answer)       # no "another question?" buttons after an answer
        self.assertNotIn('follow_up', answer)

    def test_search_records_pool_and_uses_checked_answer_count(self):
        self.dcr.api = clarify()
        self.relevant.side_effect = lambda m, c, **k: ['FAQ_21']
        result = self.send(message='medical docs')
        self.assertEqual(result['status'], 'answer')
        search = self.state['last_search']
        self.assertEqual(search['decision'], 'single_match')
        self.assertEqual(search['retrieved'], ['FAQ_11', 'FAQ_21', 'FAQ_99'])
        self.assertEqual(search['contract_version'], contract.CONTRACT_VERSION)
        self.assertEqual([(c['id'], c['tier']) for c in self.state['retrieval_result']['candidates']],
                         [('FAQ_21', 'answers')])

    def test_option_selection_shows_the_answer_and_records_it(self):
        self.dcr.api = clarify()
        asked = self.send(message='medical docs')
        answer = self.reply(asked, 'FAQ_21')
        self.assertEqual(answer['status'], 'answer')
        self.assertEqual(answer['answer']['html'], '<p>Answer FAQ_21.</p>')
        self.assertIn(('FAQ_Answered', 'FAQ_21: Question FAQ_21?'), self.dcr.executed)

    def test_option_rejection_asks_to_rephrase_and_shows_nothing(self):
        self.dcr.api = clarify()
        asked = self.send(message='medical docs')
        result = self.reply(asked, 'none')
        self.assertEqual(result['status'], 'rephrase')
        self.assertNotIn('answer', result)
        self.assertNotIn('FAQ_Answered', [e for e, _ in self.dcr.executed])
        self.assertIsNone(self.state['retrieval_prompt'])

    def test_single_match_same_topic_only_is_offered_as_related(self):
        self.dcr.api = single()
        self.tiers.side_effect = lambda m, c, **k: {'answers': [], 'related': ['FAQ_31']}
        result = self.send(message='refused?')
        self.assertEqual(result['status'], 'options')
        self.assertIs(result['related'], True)
        self.assertEqual(result['response'], rt.RELATED_ONE)
        self.assertEqual([o['value'] for o in result['prompt']['options']], ['FAQ_31', 'none'])
        self.assertNotIn('answer', result)
        self.assertNotIn('FAQ_Answered', [e for e, _ in self.dcr.executed])

    def test_related_offer_of_several_uses_the_plural_text_and_a_choice_answers_it(self):
        self.dcr.api = clarify()
        self.tiers.side_effect = lambda m, c, **k: {'answers': [], 'related': ['FAQ_11', 'FAQ_21']}
        result = self.send(message='medical docs')
        self.assertEqual((result['status'], result['response']), ('options', rt.RELATED_MANY))
        answer = self.reply(result, 'FAQ_21')
        self.assertEqual(answer['answer']['faq_id'], 'FAQ_21')

    def test_relevance_unavailable_never_answers(self):
        self.dcr.api = single()
        self.tiers.side_effect = llm.LLMError('down')
        result = self.send(message='refused?')
        self.assertEqual(result['status'], 'unavailable')
        self.assertNotIn('FAQ_Answered', [e for e, _ in self.dcr.executed])
        self.assertIsNone(self.state['retrieval_result'])

    def test_candidates_come_back_answers_first_and_unknown_ids_are_ignored(self):
        self.dcr.api = clarify()
        self.tiers.side_effect = lambda m, c, **k: {'answers': ['FAQ_99', 'nope'], 'related': ['FAQ_11', 'FAQ_99']}
        self.dcr.execute(self.state, 'FAQ_Triage', '1')
        _, kept, _ = rt.search(self.state, 'm')
        self.assertEqual([(c['id'], c['tier']) for c in kept], [('FAQ_99', 'answers'), ('FAQ_11', 'related')])

    def test_true_single_match_judged_by_the_check_is_still_answered_directly(self):
        self.dcr.api = single()
        self.assertEqual(self.send(message='refused?')['status'], 'answer')

    def test_post_check_rejects_everything_gives_no_match(self):
        self.dcr.api = single()
        self.relevant.side_effect = lambda m, c, **k: []
        result = self.send(message='how do I bake bread for my handicap?')
        self.assertEqual(result['status'], 'no_match')
        self.assertIn('No FAQ fits.', result['response'])

    def test_empty_candidate_pool_is_no_match(self):
        self.dcr.api = []
        self.assertEqual(self.send(message='x')['status'], 'no_match')
        self.assertEqual(self.tiers.call_args.args[1], [])

    def test_unavailable_is_shown_and_acknowledged(self):
        self.dcr.api = None
        result = self.send(message='x')
        self.assertEqual(result['status'], 'unavailable')
        self.assertIn('Search down', result['response'])
        self.assertIn(('FAQ_RetrievalUnavailable', ''), self.dcr.executed)

    def test_stale_prompt_rejected(self):
        self.dcr.api = single()
        self.send(message='x')
        with self.assertRaises(StateError):
            self.send(action='reply', retrieval_prompt_id='old', value='yes')

    def test_apply_leaves_the_chat_for_mitid(self):
        result = self.send(action='apply')
        self.assertEqual(result['status'], 'navigate')
        self.assertTrue(result['navigate'].startswith('/mitid?graphid='))
        self.assertEqual(self.dcr.executed, [])  # nothing runs in the FAQ simulation

    def test_apply_text_is_answered_as_a_question(self):
        self.dcr.api = single()
        self.assertEqual(self.send(message='I want to apply now')['status'], 'answer')
        self.assertIn(('FAQ_Triage', '1'), self.dcr.executed)
        self.assertNotIn('Form0:Email', [e for e, _ in self.dcr.executed])

    def test_interpretation_unavailable_leaves_dcr_alone(self):
        self.interpreter.side_effect = None
        self.interpreter.return_value = {'unavailable': True}
        self.dcr.api = single()
        self.assertEqual(self.send(message='x')['status'], 'unavailable')
        self.assertEqual(self.dcr.executed, [])

    def test_rewrite_searches_standalone_question_and_keeps_original(self):
        self.dcr.api = single()
        self.interpret_as(search_behavior='search_resolved',
                          resolved_question='How old can the medical documentation be?')
        result = self.send(message='and how old can it be?')
        self.assertIn(('FAQ_UserQuestion', transported('How old can the medical documentation be?')), self.dcr.executed)
        self.assertEqual(self.dcr.comments['FAQ_UserQuestion'], 'and how old can it be?')
        self.assertEqual(result['searched_for'], 'How old can the medical documentation be?')
        self.assertEqual(self.relevant.call_args.args[0], 'How old can the medical documentation be?')

    def test_self_contained_question_is_not_marked_as_rewritten(self):
        self.dcr.api = single()
        result = self.send(message='Who can get it?')
        self.assertNotIn('searched_for', result)
        self.assertEqual(self.dcr.comments['FAQ_UserQuestion'], '')

    def test_reply_without_prompt_does_not_search(self):
        self.interpret_as(intent='clarification_reply', search_behavior='no_search')
        self.assertEqual(self.send(message='yes')['status'], 'rephrase')
        self.assertNotIn('FAQ_UserQuestion', [e for e, _ in self.dcr.executed])

    def test_end_shows_goodbye_from_dcr(self):
        self.interpret_as(intent='end_conversation', search_behavior='no_search')
        result = self.send(message="thanks, that's all")
        self.assertEqual(result['status'], 'ended')
        self.assertIn('Goodbye', result['response'])
        self.assertIn(('FAQ_Goodbye', ''), self.dcr.executed)

    def test_welcome_without_welcome_event_uses_scope_and_default_examples(self):
        self.assertEqual([e['id'] for e in self.welcome['examples']], rt.DEFAULT_EXAMPLES)
        self.assertTrue(all(e['question'] for e in self.welcome['examples']))

    def test_welcome_event_supplies_text_and_examples(self):
        from tests.test_retrieval_runtime import ev
        self.dcr.events['FAQ_Welcome'] = ev('FAQ_Welcome', tags='FAQWelcome,Example:FAQ_21,Example:FAQ_09',
                                            description='<p>Hi, I am here to help.</p>')
        welcome = rt.initialize(self.state, self.dcr.read(self.state))
        self.assertEqual(welcome['response'], '<p>Hi, I am here to help.</p>')
        self.assertEqual([e['id'] for e in welcome['examples']], ['FAQ_21', 'FAQ_09'])

    def test_example_is_answered_directly_without_llm_triage(self):
        self.dcr.api = single()
        answer = self.send(action='example', faq_id='FAQ_31')
        self.assertEqual(answer['status'], 'answer')
        self.assertEqual(answer['answer']['faq_id'], 'FAQ_31')
        self.assertIn(('FAQ_Triage', '1'), self.dcr.executed)
        self.assertEqual(self.dcr.comments['FAQ_Triage'], 'example question chosen by the applicant')
        self.assertIn(('FAQ_UserQuestion', transported(rt.faq_titles()['FAQ_31'])), self.dcr.executed)
        self.interpreter.assert_not_called()

    def test_example_not_returned_by_its_title_falls_back_to_options(self):
        self.dcr.api = clarify()
        result = self.send(action='example', faq_id='FAQ_31')
        self.assertEqual(result['status'], 'options')
        with self.assertRaises(StateError):
            self.send(action='example', faq_id='FAQ_00')

    def test_idle_end_is_recorded_in_dcr(self):
        result = self.send(action='end', reason='idle')
        self.assertEqual(result['status'], 'ended')
        self.assertIn('Goodbye', result['response'])
        self.assertIn(('FAQ_Triage', '4'), self.dcr.executed)
        self.assertEqual(self.dcr.comments['FAQ_Triage'], 'idle timeout (no activity)')
        self.assertIn(('FAQ_Goodbye', ''), self.dcr.executed)

    def test_graph_without_triage_cannot_admit_typed_questions(self):
        self.dcr.drop_triage()
        self.dcr.api = single()
        with self.assertRaises(StateError):
            self.send(message='x')
        self.assertEqual(self.dcr.executed, [])


class RetrievalLLMSchemaTests(unittest.TestCase):
    class Client:
        def __init__(self, out):
            self.out = out
            self.responses = self

        def create(self, **kwargs):
            self.kwargs = kwargs
            return type('R', (), {'status': 'completed', 'output_text': json.dumps(self.out)})()

    def settings(self):
        from dcrai.llm import openchat
        return openchat.Settings()

    def test_relevance_checks_receive_full_answer(self):
        answer = 'A' * 320 + ' important conclusion.'
        candidate = {'id': 'FAQ_1', 'question': 'Does it apply?', 'answer': answer}
        client = self.Client({'answers': ['FAQ_1'], 'related': [], 'reason': ''})
        llm.relevance_tiers('Does it apply?', [candidate], client=client, settings=self.settings())
        sent = json.loads(client.kwargs['input'])
        self.assertEqual(sent['faq_questions'][0]['answer'], answer)


    def test_relevance_tiers_schema_is_disjoint(self):
        client = self.Client({'answers': ['FAQ_1'], 'related': ['FAQ_1', 'FAQ_2', 'FAQ_2'], 'reason': ''})
        got = llm.relevance_tiers('m', [{'id': 'FAQ_1', 'question': 'a'}, {'id': 'FAQ_2', 'question': 'b'}],
                                  client=client, settings=self.settings())
        self.assertEqual(got, {'answers': ['FAQ_1'], 'related': ['FAQ_2']})
        schema = client.kwargs['text']['format']['schema']
        self.assertEqual(schema['required'], ['answers', 'related', 'reason'])
        self.assertEqual(schema['properties']['answers']['items']['enum'], ['FAQ_1', 'FAQ_2'])
        self.assertEqual(client.kwargs['instructions'], llm.RELEVANCE_TIERS_PROMPT)
        self.assertEqual(llm.relevance_tiers('m', [], client=client, settings=self.settings()),
                         {'answers': [], 'related': []})

    def test_pick_followup_none(self):
        client = self.Client({'value': 'none', 'reason': ''})
        self.assertIsNone(llm.pick_followup('m', 'q', [{'value': '1', 'label': 'x'}], client=client,
                                            settings=self.settings()))


class DecisionsTests(unittest.TestCase):
    def test_followup_predicates_use_only_allowed_selector_items(self):
        items = [{'value': '1', 'label': 'First question?'}, {'value': '2', 'label': 'Second question?'}]
        response = Mock(status_code=200, json=lambda: {'answers': {
            'same_0': {'type': 'noul', 'noul': 0.4}, 'same_1': {'type': 'noul', 'noul': 0.85},
        }})
        with patch.dict('os.environ', {'OPENROUTER_API_KEY': 'fixture'}), \
                patch('dcrai.llm.provider._request', return_value=response) as transport:
            self.assertEqual(rt.pick_followup('Fictional original', 'Fictional FAQ?', items), '2')
        body = transport.call_args.kwargs['json']
        self.assertEqual(body['state'], 'Answered FAQ: Fictional FAQ?')
        self.assertEqual(list(body['questions']), ['same_0', 'same_1'])
        self.assertIn('Second question?', body['questions']['same_1']['instructions'])

    def test_followup_generation_fallback_requires_an_eligible_decisions_failure(self):
        items = [{'value': '1', 'label': 'Fictional question?'}]
        error = llm.LLMError('Fictional transport error')
        with patch.object(llm, 'pick_followup_decisions', side_effect=error), \
                patch.object(llm, 'pick_followup', return_value='1') as fallback:
            with self.assertRaises(llm.LLMError):
                rt.pick_followup('Original', 'FAQ?', items)
            fallback.assert_not_called()
            error.fallback_allowed = True
            self.assertEqual(rt.pick_followup('Original', 'FAQ?', items), '1')
            fallback.assert_called_once_with('Original', 'FAQ?', items)


class InteractionLogTests(unittest.TestCase):
    """Spec 01 R11, R12: outcome and reaction events, the chat log start, and the turn counter. No message text."""

    def setUp(self):
        import tempfile
        import dcrai.observability.interaction_log as ilog
        self.ilog = ilog
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patch.object(ilog, 'DIRECTORY', self.tmp.name).start()
        patch.object(ilog, 'ENABLED', True).start()
        self.addCleanup(patch.stopall)
        self.dir = Path(self.tmp.name)

    def lines(self, state, *kinds):
        path = self.dir / f"{state['interaction']['id']}.jsonl"
        rows = [json.loads(x) for x in path.read_text(encoding='utf-8').splitlines()]
        return [r for r in rows if not kinds or r['kind'] in kinds]

    def test_start_records_the_interface_and_marks_a_missing_one_unknown(self):
        # Spec 02 R9 and R22: the start line always carries the interface; a caller that passes none is 'unknown'.
        chat, other = {}, {}
        self.ilog.start(chat, '1', '2', interface='chat')
        with self.assertLogs('dcrai.observability.interaction_log', level='WARNING'):
            self.ilog.start(other, '1', '2')
        self.assertEqual(self.lines(chat, 'start')[0]['interface'], 'chat')
        self.assertEqual(self.lines(other, 'start')[0]['interface'], 'unknown')

    def test_log_outcome_and_reaction_carry_ids_and_no_text(self):
        state = {'turn': 3}
        self.ilog.start(state, '1', '2', interface='chat')
        shown = [dict(id='FAQ_21', question='Secret question text?', answer='Secret answer text.')]
        rt.log_outcome(state, 'chat', 'confirm', 6, shown, 'typed')
        rt.log_outcome(state, 'chat', 'answer', 4, ['FAQ_31'], 'typed', same_faq=True)
        state['turn'] = 4
        rt.log_reaction(state, 'chat', 'confirm', 'rejected', turn=3)
        rt.log_reaction(state, 'chat', 'confirm', 'accepted', faq_id='FAQ_21', turn=3)
        rows = self.lines(state, 'faq_outcome', 'faq_reaction')
        first, second, rejected, accepted = rows
        self.assertEqual((first['kind'], first['interface'], first['turn'], first['outcome'], first['outcome_row']),
                         ('faq_outcome', 'chat', 3, 'confirm', 6))
        self.assertEqual((first['faq_ids'], first['via']), (['FAQ_21'], 'typed'))
        self.assertIs(second['same_faq'], True)
        self.assertEqual((rejected['kind'], rejected['turn'], rejected['outcome'], rejected['next_action']),
                         ('faq_reaction', 3, 'confirm', 'rejected'))
        self.assertNotIn('faq_id', rejected)
        self.assertEqual(accepted['faq_id'], 'FAQ_21')
        text = (self.dir / f"{state['interaction']['id']}.jsonl").read_text(encoding='utf-8')
        self.assertNotIn('Secret', text)

    def test_chat_logs_outcome_and_reaction_without_text(self):
        dcr = FakeDCR()
        dcr.mock_catalogue(self)
        state = {'graph_id': 1, 'simulation_id': 2}
        message = 'my private question about medical docs'
        with patch.object(rt.repo, 'get_raw_events', side_effect=dcr.read), \
             patch.object(rt.repo, 'execute_raw_event', side_effect=dcr.execute), \
             patch.object(rt.cv3, 'interpret', side_effect=interpret_new_question), \
             patch.object(llm, 'relevance_tiers', side_effect=lambda m, c, **k: {'answers': ['FAQ_21', 'FAQ_11'],
                                                                                'related': []}), \
             patch.object(llm, 'pick_followup', return_value=None):
            self.ilog.start(state, '1', '2', interface='chat')
            rt.initialize(state, dcr.read(state))
            dcr.api = clarify()
            asked = rt.handle(state, {'message': message})
            rt.handle(state, {'action': 'reply', 'retrieval_prompt_id': asked['prompt']['id'], 'value': 'none'})
        rows = self.lines(state, 'faq_outcome', 'faq_reaction')
        outcome, reaction = rows
        self.assertEqual((outcome['interface'], outcome['turn'], outcome['outcome'], outcome['outcome_row']),
                         ('chat', 1, 'clarify', 7))
        self.assertEqual((outcome['faq_ids'], outcome['via']), (['FAQ_21', 'FAQ_11'], 'typed'))
        self.assertEqual((reaction['interface'], reaction['turn'], reaction['outcome'], reaction['next_action']),
                         ('chat', 1, 'clarify', 'none_of_these'))
        raw = '\n'.join(json.dumps(r) for r in rows)
        for text in (message, 'Question FAQ_21?', 'Answer FAQ_21'):
            self.assertNotIn(text, raw)

    def test_handle_counts_a_turn_for_a_message_an_example_and_a_reply(self):
        dcr = FakeDCR()
        dcr.mock_catalogue(self)
        state = {'graph_id': 1, 'simulation_id': 2}
        with patch.object(rt.repo, 'get_raw_events', side_effect=dcr.read), \
             patch.object(rt.repo, 'execute_raw_event', side_effect=dcr.execute), \
             patch.object(rt.cv3, 'interpret', side_effect=interpret_new_question), \
             patch.object(llm, 'relevance_tiers', side_effect=lambda m, c, **k: {'answers': [x['id'] for x in c],
                                                                                'related': []}), \
             patch.object(llm, 'pick_followup', return_value=None):
            rt.initialize(state, dcr.read(state))
            dcr.api = clarify()
            options = rt.handle(state, {'message': 'medical docs'})
            self.assertEqual(state['turn'], 1)
            rt.handle(state, {'action': 'reply', 'retrieval_prompt_id': options['prompt']['id'], 'value': 'none'})
            self.assertEqual(state['turn'], 2)
            dcr.api = single()
            rt.handle(state, {'action': 'example', 'faq_id': 'FAQ_01'})
            self.assertEqual(state['turn'], 3)

    def test_init_starts_an_interaction_log_on_retrieval_graphs(self):
        from xml.etree.ElementTree import Element
        from app import create_app
        from dcrai.web import app as webapp
        dcr = FakeDCR()
        dcr.mock_catalogue(self)
        application = create_app({'graph_id': '5', 'api_key': 'test', 'token': 'test',
                                  'root_url': 'https://example.com/'})
        # This historical logging test explicitly enables the observer.
        with patch.object(self.ilog, 'ENABLED', True), \
             patch.object(webapp.repo, 'get_graph', return_value=Element('dcrgraph', title='FAQ')), \
             patch.object(webapp.repo, 'create_simulation', return_value=77), \
             patch.object(webapp.repo, 'get_events', side_effect=lambda s: dcr.read(s)):
            response = application.test_client().post('/init', json={'graph_id': '5'},
                                                      headers={'X-Session-ID': 'chat-log'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['status'], 'welcome')
        session = application.extensions['pilot_sessions']['chat-log']
        self.assertTrue(session['interaction']['id'])
        started = self.lines(session, 'start')
        self.assertEqual(len(started), 1)
        self.assertEqual((started[0]['interface'], started[0]['graph_id'], started[0]['simulation_id']),
                         ('chat', '5', 77))


class TurnFake(FakeDCR):
    """The chat graph after spec 03: Session_Chat, TurnOutcome (the execute makes exactly its outcome event pending),
    the outcome texts and the handover events."""

    def __init__(self, session=True, turn_outcome=True, handover=True, texts=None):
        super().__init__()
        if session:
            self.events['Session_Chat'] = ev('Session_Chat')
        if turn_outcome:
            for event_id in (ort.TURN_START, ort.RESULT, *ort.GATES):
                self.events[event_id] = ev(event_id)
            self.events[ort.TABLE] = ev(ort.TABLE, roles='Robot')
            self.events['TurnOutcome'] = ev('TurnOutcome', dtype='choice',
                                            choice=', '.join(f'{v} ({v})' for v in oc.OUTCOMES))
            for name in ('Answer', 'Confirm', 'Offer', 'Clarify'):
                self.events[f'Outcome_{name}'] = ev(f'Outcome_{name}', tags='OutcomeMessage',
                                                    description=f'<p>{name} text from DCR.</p>')
        if handover:
            self.events['Help_Escalate'] = ev('Help_Escalate', dtype='choice', tags='FAQEscalation',
                                              choice='Asked (1), Misses (2), Deadline (3), Distress (4)')
            self.events['Help_Handover'] = ev('Help_Handover', tags='FAQHandover',
                                              description='<p>Use the contact options on SU.dk.</p>')
        for eid, text in (texts or {}).items():
            self.events[eid] = ev(eid, description=f'<p>{text}</p>')

    def execute(self, state, eid, value, comment='', role=None):
        done = super().execute(state, eid, value, comment, role)
        if done and eid == ort.GATES[-1]:
            scope, search, relevance, clarified = [self.events[gate]['value'] for gate in ort.GATES]
            row, outcome = oc.table(scope, search, relevance, int(clarified))
            self.events[ort.RESULT].update(executed='now', value=f'result {row}:{outcome}')
        if done and eid == ort.TURN_OUTCOME:
            for outcome, event_id in oc.OUTCOME_EVENT.items():
                if event_id in self.events:
                    self.events[event_id]['pending'] = outcome == value
        if done and eid == 'Help_Escalate' and 'Help_Handover' in self.events:
            self.events['Help_Handover']['pending'] = True
        return done

    def names(self, eid=None):
        return [e for e, _ in self.executed if eid is None or e == eid]


class OutcomeTableChatTests(unittest.TestCase):
    """Spec 03 section 5.5, chat rows. A fake DCR with TurnOutcome and a fake LLM; no model, no network."""

    def build(self, **kwargs):
        import tempfile
        import dcrai.observability.interaction_log as ilog
        self.ilog = ilog
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patch.object(ilog, 'DIRECTORY', self.tmp.name).start()
        patch.object(ilog, 'ENABLED', True).start()
        self.dir = Path(self.tmp.name)
        self.dcr = TurnFake(**kwargs)
        self.dcr.mock_catalogue(self)
        self.interpreter = patch.object(rt.cv3, 'interpret', side_effect=interpret_new_question).start()
        self.state = {'graph_id': 1, 'simulation_id': 2}
        patch.object(rt.repo, 'get_raw_events', side_effect=self.dcr.read).start()
        patch.object(rt.repo, 'execute_raw_event', side_effect=self.dcr.execute).start()
        _, self.relevant = patch_tiers()
        self.addCleanup(patch.stopall)
        self.ilog.start(self.state, '1', '2', interface='chat')
        self.welcome = rt.initialize(self.state, self.dcr.read(self.state))

    def setUp(self):
        self.build()

    def outcomes(self):
        path = self.dir / f"{self.state['interaction']['id']}.jsonl"
        rows = [json.loads(x) for x in path.read_text(encoding='utf-8').splitlines()]
        return [r for r in rows if r['kind'] == 'faq_outcome']

    def send(self, message='a question'):
        return rt.handle(self.state, {'message': message})

    def reply(self, result, value):
        return rt.handle(self.state, {'action': 'reply', 'retrieval_prompt_id': result['prompt']['id'], 'value': value})

    def test_single_checked_answer_settles_row_4_in_dcr(self):
        self.dcr.api = clarify()
        self.relevant.side_effect = lambda m, c, **k: ['FAQ_21']
        result = self.send('medical docs')
        self.assertEqual(result['status'], 'answer')
        outcome, = self.outcomes()
        self.assertEqual((outcome['outcome'], outcome['outcome_row']), ('answer', 4))
        self.assertEqual(outcome['outcome_inputs'], dict(scope='in_scope', search='single', relevance='one_answers',
                                                        clarified=0, misses=0))
        self.assertEqual(outcome['outcome_source'], 'dcr')
        order = self.dcr.names()
        self.assertEqual(order[order.index(ort.TURN_START):order.index('Outcome_Answer') + 1],
                         [ort.TURN_START, *ort.GATES, ort.TURN_OUTCOME, 'Outcome_Answer'])

    def test_second_list_after_clarify_is_offer_row_8(self):
        self.dcr.api = clarify()
        self.relevant.side_effect = lambda m, c, **k: ['FAQ_11', 'FAQ_21']
        first = self.send('medical docs')
        self.assertEqual((first['status'], first['response']), ('options', 'Clarify text from DCR.'))
        self.assertEqual(self.state['outcome']['clarified'], 1)
        second = self.send('medical docs again')
        self.assertEqual(second['status'], 'options')
        self.assertNotIn('related', second)
        self.assertEqual([(r['outcome'], r['outcome_row']) for r in self.outcomes()], [('clarify', 7), ('offer', 8)])

    def test_second_miss_adds_handover(self):
        self.dcr.api = []
        first = self.send('nothing like this')
        self.assertEqual(first['status'], 'no_match')
        self.assertNotIn('handover', first)
        second = self.send('still nothing')
        self.assertEqual(second['status'], 'no_match')
        self.assertIn('No FAQ fits', second['response'])
        self.assertEqual(second['handover']['reason'], 2)
        self.assertEqual(second['handover']['html'], '<p>Use the contact options on SU.dk.</p>')
        third = self.send('and again')
        self.assertEqual(third['status'], 'no_match')
        self.assertNotIn('handover', third)
        self.assertEqual(self.dcr.names('Help_Escalate'), ['Help_Escalate'])    # once per session
        self.assertEqual([r['outcome'] for r in self.outcomes()], ['not_covered', 'handover', 'not_covered'])

    def test_reject_twice_in_a_row_adds_handover_once(self):
        self.dcr.api = clarify()
        self.relevant.side_effect = lambda m, c, **k: ['FAQ_21', 'FAQ_11']
        first = self.reply(self.send('medical docs'), 'none')
        self.assertEqual(first['status'], 'rephrase')
        self.assertNotIn('handover', first)
        second = self.reply(self.send('medical docs 2'), 'none')
        self.assertEqual(second['handover']['reason'], 2)

    def test_a_shown_answer_resets_the_miss_run(self):
        self.dcr.api = []
        self.send('nothing')
        self.dcr.api = single()
        self.assertEqual(self.send('refused without assessment?')['status'], 'answer')
        self.dcr.api = []
        self.assertNotIn('handover', self.send('nothing again'))

    def test_person_request_is_handover_reason_1(self):
        self.interpreter.side_effect = lambda *args, **kwargs: interpret_new_question(*args, **kwargs, intent='handover_request')
        result = self.send('I want to talk to a person')
        self.assertEqual(result['status'], 'handover')
        self.assertEqual(result['handover']['reason'], 1)
        self.assertNotIn('FAQ_UserQuestion', self.dcr.names())
        self.assertEqual([r['outcome'] for r in self.outcomes()], ['handover'])

    def test_chat_does_not_fire_determination(self):
        self.assertTrue(self.dcr.events[SEL]['enabled'])
        self.dcr.api = single()
        answer = self.send('refused without assessment?')
        self.assertEqual(answer['status'], 'answer')
        self.assertNotIn(SEL, self.dcr.names())
        self.assertNotIn('prompt', answer)

    def test_initialize_executes_session_chat_only_if_present(self):
        self.assertEqual(self.dcr.names('Session_Chat'), ['Session_Chat'])
        patch.stopall()
        self.build(session=False)
        self.assertEqual(self.dcr.names('Session_Chat'), [])
        self.assertEqual(self.welcome['status'], 'welcome')

    def test_out_of_scope_acknowledged_once(self):
        self.interpreter.side_effect = lambda *args, **kwargs: interpret_new_question(*args, **kwargs, scope='out_of_scope', search_behavior='no_search')
        result = self.send('What is the weather?')
        self.assertEqual(result['status'], 'out_of_scope')
        self.assertIn('Outside scope', result['response'])
        self.assertEqual(self.dcr.names('FAQ_OutOfScope'), ['FAQ_OutOfScope'])
        self.assertIn(('TurnOutcome', 'out_of_scope'), self.dcr.executed)
        self.assertEqual([r['outcome_row'] for r in self.outcomes()], [1])

    def test_clarify_text_comes_from_dcr_event(self):
        self.dcr.api = clarify()
        self.relevant.side_effect = lambda m, c, **k: ['FAQ_21', 'FAQ_11']
        self.assertEqual(self.send('medical docs')['response'], 'Clarify text from DCR.')

    def test_clarify_text_falls_back_to_the_host_string(self):
        patch.stopall()
        self.build(turn_outcome=False)
        self.dcr.api = clarify()
        self.relevant.side_effect = lambda m, c, **k: ['FAQ_21', 'FAQ_11']
        self.assertEqual(self.send('medical docs')['response'], 'I found a few questions that may fit. Which one is closest?')
        self.assertNotIn('TurnOutcome', self.dcr.names())     # R12: a graph without the table is untouched

    def test_settled_outcome_is_written_into_dcr_before_the_text_is_shown(self):
        self.dcr.api = []
        result = self.send('nothing like this')
        order = self.dcr.names()
        self.assertLess(order.index('TurnOutcome'), order.index('FAQ_NoMatch'))
        self.assertEqual(self.dcr.names('FAQ_NoMatch'), ['FAQ_NoMatch'])
        self.assertIn('No FAQ fits', result['response'])


if __name__ == '__main__':
    unittest.main()
