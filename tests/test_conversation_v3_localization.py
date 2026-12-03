"""Finite host UI localization never rewrites mapped FAQ policy content."""
import copy
import unittest

from dcrai.chat import conversation_runtime as cv3
from dcrai.chat import retrieval_runtime as rr
from tests import test_conversation_v3_integration as fixtures


class LocalizationTests(unittest.TestCase):
    def test_determination_labels_and_stored_prompt_match_stable_values(self):
        state = {'conversation_language': 'da', 'retrieval_prompt': {
            'id': 'p1', 'kind': 'determination', 'text': 'A mapped graph question?',
            'choices': [{'value': 'true', 'label': 'Yes'}, {'value': 'false', 'label': 'No'}]}}
        result = {'status': 'answer', 'response': '', 'prompt': {
            'id': 'p1', 'kind': 'determination', 'text': 'A mapped graph question?',
            'options': copy.deepcopy(state['retrieval_prompt']['choices'])}}
        cv3.localize_result(state, result)
        self.assertEqual([c['label'] for c in result['prompt']['options']], ['Ja', 'Nej'])
        self.assertEqual(state['retrieval_prompt']['choices'], result['prompt']['options'])
        self.assertEqual([c['value'] for c in result['prompt']['options']], ['true', 'false'])
        self.assertEqual(result['prompt']['text'], 'A mapped graph question?')

    def test_mapped_faq_questions_answers_citations_and_application_fields_untouched(self):
        result = {'status': 'answer', 'response': 'Yes',
                  'answer': {'question': 'Yes', 'answer': 'Yes', 'citation': 'Yes'},
                  'faq_response': 'Yes', 'faq_question': 'Yes', 'faq_citation': 'Yes',
                  'field': {'label': 'Yes', 'options': [{'value': 'yes', 'label': 'Yes'}]},
                  'candidates': [{'candidate_key': 'FAQ_1', 'question': 'Yes'}],
                  'outcomes': ['Yes'], 'answered': {'question': 'Yes', 'value': 'Yes'}}
        before = copy.deepcopy(result)
        cv3.localize_result({'conversation_language': 'da'}, result)
        self.assertEqual(result, before)

    def test_fixed_host_sentinels_only_in_catalogue_and_clarification_options(self):
        state = {'conversation_language': 'da', 'retrieval_prompt': {
            'id': 'p1', 'kind': 'conversation_clarify', 'text': 'Which item do you mean?',
            'choices': [{'value': '0', 'label': 'Something else'}, {'value': 'none', 'label': 'Something else'}],
            'queries': {'Something else': 'What does Something else require?'}}}
        result = {'status': 'reference_clarify', 'response': 'Which item do you mean?', 'prompt': {
            'id': 'p1', 'kind': 'conversation_clarify', 'text': 'Which item do you mean?',
            'options': copy.deepcopy(state['retrieval_prompt']['choices'])}}
        cv3.localize_result(state, result)
        self.assertEqual(result['prompt']['options'][0]['label'], 'Something else')
        self.assertEqual(result['prompt']['options'][1]['label'], 'Noget andet')
        self.assertEqual(state['retrieval_prompt']['queries'], {'Something else': 'What does Something else require?'})
        self.assertEqual(state['retrieval_prompt']['text'], result['prompt']['text'])

    def test_help_match_text_localized_but_canonical_candidates_remain_verbatim(self):
        state = {'conversation_language': 'da', 'application_match': {
            'id': 'm1', 'kind': 'confirm', 'candidates': [{'id': 'FAQ_1', 'question': 'Yes'}]}}
        result = {'status': 'faq_confirm', 'match_id': 'm1', 'response': 'Is this what you are asking?',
                  'candidates': [{'candidate_key': 'FAQ_1', 'question': 'Yes'}]}
        cv3.localize_result(state, result)
        self.assertEqual(result['response'], 'Er det dette, du spørger om?')
        self.assertEqual(state['application_match']['text'], result['response'])
        self.assertEqual(result['candidates'][0]['question'], 'Yes')
        self.assertEqual(state['application_match']['candidates'][0]['question'], 'Yes')

    def test_unknown_text_and_html_untouched(self):
        original = {'response': '<div>Try again</div>', 'follow_up': 'An unknown graph sentence',
                    'actions': [{'action': 'rephrase', 'label': 'Try again'}]}
        result = cv3.localize_result({'conversation_language': 'da'}, copy.deepcopy(original))
        self.assertEqual(result['response'], original['response'])
        self.assertEqual(result['follow_up'], original['follow_up'])
        self.assertEqual(result['actions'][0], {'action': 'rephrase', 'label': 'Prøv igen'})

    def test_observed_scope_and_end_paragraphs_are_exact_ui_translations(self):
        scope = ('That is outside what I can help with here. I answer questions about handicaptillæg, the SU '
                 'disability supplement: eligibility, your impairment and ability to work, medical documentation, '
                 'applying and decisions, and payments. Try asking about one of those.')
        ended = 'Thank you for your questions. You can come back and ask another question at any time.'
        for status, english in [('out_of_scope', scope), ('ended', ended)]:
            result = cv3.localize_result({'conversation_language': 'da'}, {
                'status': status, 'response': '<p>' + english + '</p>',
                'answer': {'question': english, 'answer': english, 'citation': english}})
            self.assertTrue(result['response'].startswith('<p>'))
            self.assertTrue(result['response'].endswith('</p>'))
            self.assertNotEqual(result['response'], '<p>' + english + '</p>')
            self.assertEqual(result['answer'], {'question': english, 'answer': english, 'citation': english})

    def test_language_switch_and_initial_english(self):
        @cv3.localize_turn
        def turn(state, language=None):
            if language:
                state['conversation_language'] = language
            return {'response': 'Type your question in your own words.'}
        state = {}
        self.assertEqual(turn(state)['response'], 'Type your question in your own words.')
        self.assertEqual(turn(state, 'da')['response'], 'Skriv dit spørgsmål med dine egne ord.')
        self.assertEqual(turn(state, 'en')['response'], 'Type your question in your own words.')


class DeterminationSelectionLocalizationTests(unittest.TestCase):
    def setUp(self):
        fixtures.ConversationV3IntegrationTests.setUp(self)

    def test_recorded_selection_is_the_label_actually_shown(self):
        self.state['conversation_language'] = 'da'
        self.fake.events['Det31_Ask'].update(included=True, enabled=True, pending=True)
        prompt = rr.determination_prompt(self.state, self.fake.read(self.state))
        result = cv3.localize_result(self.state, {'status': 'answer', 'prompt': prompt})
        self.assertEqual(result['prompt']['options'][0]['label'], 'Ja')
        answered = rr.answer_determination(self.state, rr.current(self.state), 'true')
        self.assertEqual(answered['answered']['value'], 'Ja')
        turns = rr.conversation_state(self.state).turns
        self.assertTrue(any(turn.get('text') == 'Ja' for turn in turns))
