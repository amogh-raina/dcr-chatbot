"""Shared V3 language interpretation and the narrow live DCR choice boundary."""
import logging

from dcrai.chat import conversation
from dcrai.llm import retrieval_llm

log = logging.getLogger(__name__)


def interpret(state, payload, message, prompt=None, field_context=None):
    from dcrai.chat import retrieval_runtime as rr
    context = rr.conversation_state(state)
    try:
        proposal = conversation.interpret_turn_v3(
            message, context, prompt=prompt, field_context=field_context,
            scope_policy=rr.scope_text(payload))
    except retrieval_llm.LLMError:
        # Provider payloads and applicant text do not belong in this diagnostic.
        log.warning('Conversation V3 interpretation unavailable')
        state['conversation_interpretation'] = {'status': 'unavailable', 'turn': state.get('turn')}
        return {'unavailable': True}
    from dcrai import reliability
    if reliability.active():
        reliability.ensure_active('context_commit')
    context.apply_interpretation_v3(message, proposal)
    state['conversation_language'] = proposal.get('language', 'en')
    state['conversation_interpretation'] = dict(
        status='ok', turn=state.get('turn'), **{key: proposal[key] for key in (
            'schema_version', 'intent', 'scope', 'search_behavior', 'context_references', 'language')})
    if 'correction_scope' in proposal:
        state['conversation_interpretation']['correction_scope'] = proposal['correction_scope']
    return proposal


def text(state, en, da):
    return da if state.get('conversation_language') == 'da' else en


def unavailable(state):
    return text(state, 'I am having trouble interpreting questions right now. Please try again.',
                'Jeg har problemer med at forstå spørgsmål lige nu. Prøv igen.')


def gate(state, payload, value):
    """A language proposal never grants permission to execute a DCR event."""
    from dcrai.chat import retrieval_runtime as rr
    triage = rr.event(payload, rr.TRIAGE)
    if not triage or triage.get('enabled') is not True:
        raise rr.StateError('DCR is not accepting questions right now.')
    allowed = {str(c['value']) for c in rr.choices(triage)}
    if value not in allowed or allowed - {'1', '2', '4', '5'}:
        raise rr.StateError('FAQ_Triage does not match the conversation contract.')
    rr.execute(state, rr.TRIAGE, value, 'conversation.v3 validated interpretation')


def clarification(state, message, proposal):
    from dcrai.chat import retrieval_runtime as rr
    result = rr.conversation_clarification(state, message, proposal)
    if result.get('prompt'):
        # Resolved alternatives are never accepted from a later browser request.
        current = state.get('retrieval_prompt') or {}
        current['queries'] = dict(proposal.get('clarification_queries') or {})
    return result


def handle(state, payload, message, prompt):
    from dcrai.chat import retrieval_runtime as rr
    proposal = interpret(state, payload, message, prompt=prompt)
    if proposal.get('unavailable'):
        return rr.respond('unavailable', unavailable(state))
    if proposal.get('intent') == 'clarification_reply' and prompt and proposal.get('prompt_reply_value') is not None:
        return rr.reply_to_prompt(state, prompt, proposal['prompt_reply_value'])
    if proposal['intent'] == 'handover_request':
        result = rr.person_request(state, payload)
        if result:
            return result
        return rr.respond('unavailable', text(state, 'Personal assistance is currently unavailable.',
                                             'Personlig hjælp er ikke tilgængelig lige nu.'))
    if proposal['intent'] == 'end_conversation' or proposal['scope'] == 'out_of_scope':
        gate(state, payload, '4' if proposal['intent'] == 'end_conversation' else '5')
        return rr.follow_dcr(state, message, None)
    if proposal['search_behavior'] in ('clarify', 'no_search') or proposal['scope'] == 'uncertain':
        gate(state, payload, '2')
        state['retrieval_prompt'] = None
        if proposal.get('clarification'):
            return clarification(state, message, proposal)
        return rr.respond('rephrase', text(state, 'Please tell me what you would like to know about handicaptillæg.',
                                           'Hvad vil du gerne vide om handicaptillæg?'))
    gate(state, payload, '1')
    admitted = rr.refresh(state)
    question = rr.event(admitted, rr.INPUT)
    if not question or question.get('enabled') is not True:
        raise rr.StateError('DCR did not admit the question.')
    query = message if proposal['search_behavior'] == 'search_original' else proposal['resolved_question']
    return rr.ask(state, admitted, message, query)


def select_clarification(state, payload, prompt, value):
    from dcrai.chat import retrieval_runtime as rr
    current = rr.current(state)
    if not current or current.get('id') != prompt.get('id'):
        raise rr.StateError('That clarification has expired. Please ask again.')
    if value not in [str(choice['value']) for choice in current.get('choices', [])]:
        raise rr.StateError('That option is not available. Please choose again.')
    prompt = current
    if value == 'none':
        rr.conversation_state(state).clear_pending_clarification()
        state['retrieval_prompt'] = None
        return rr.respond('rephrase', text(state, 'Please tell me what you mean.', 'Beskriv hvad du mener.'))
    label = next((c['label'] for c in prompt['choices'] if c['value'] == value), None)
    query = (prompt.get('queries') or {}).get(label)
    if not query:
        raise rr.StateError('That clarification has expired. Please ask again.')
    gate(state, payload, '1')
    admitted = rr.refresh(state)
    question = rr.event(admitted, rr.INPUT)
    if not question or question.get('enabled') is not True:
        raise rr.StateError('DCR did not admit the question.')
    context = rr.conversation_state(state)
    context.record_selection(label, value, prompt_id=prompt['id'])
    context.clear_pending_clarification()
    context.active_thread.update(subject=label, resolved_question=query, unresolved_aspects=[])
    return rr.ask(state, admitted, prompt.get('message') or label, query)


# Deliberately finite UI translations. Never translate arbitrary graph policy,
# catalogue questions/answers/citations, inferred text, or application fields.
_DANISH_UI = {
    'Yes': 'Ja',
    'No': 'Nej',
    'None of these': 'Ingen af disse',
    'Something else': 'Noget andet',
    'Yes, show the answer': 'Ja, vis svaret',
    'No, that is not it': 'Nej, det var ikke det',
    'Yes, search for it': 'Ja, søg efter det',
    'No, something else': 'Nej, noget andet',
    'Try again': 'Prøv igen',
    'Rephrase my question': 'Omformuler mit spørgsmål',
    'Is this what you are asking?': 'Er det dette, du spørger om?',
    'I found a few questions that may fit. Which one is closest?':
        'Jeg fandt nogle spørgsmål, der måske passer. Hvilket er nærmest?',
    'No FAQ answers exactly this. These are on the same topic and may help:':
        'Ingen FAQ besvarer præcis dette. Disse handler om samme emne og kan måske hjælpe:',
    'No FAQ answers exactly this. This one is on the same topic and may help:':
        'Ingen FAQ besvarer præcis dette. Denne handler om samme emne og kan måske hjælpe:',
    'Is your question about handicaptillæg, the SU disability supplement?':
        'Handler dit spørgsmål om handicaptillæg til SU?',
    'Could you rephrase your question? A few more words about your situation help.':
        'Kan du omformulere dit spørgsmål? Skriv gerne lidt mere om din situation.',
    'One more question so the answer fits your situation (you can skip it):':
        'Et spørgsmål mere, så svaret passer til din situation (du kan springe det over):',
    'Please tell me what you mean.': 'Beskriv hvad du mener.',
    'Please tell me which item you mean.': 'Beskriv hvilken ting du mener.',
    'Type your question in your own words.': 'Skriv dit spørgsmål med dine egne ord.',
    'Try asking in other words, for example with the situation you are in.':
        'Prøv at spørge med andre ord, for eksempel ved at beskrive din situation.',
    'I want to make sure I understand.': 'Jeg vil gerne sikre mig, at jeg forstår dig.',
    'Which item do you mean?': 'Hvilken ting mener du?',
    'What are you referring to? Please name the item.': 'Hvad henviser du til? Skriv hvad du mener.',
    'I could not understand the reference. Please name the item and try again.':
        'Jeg kunne ikke forstå henvisningen. Skriv hvad du mener, og prøv igen.',
    'I did not catch which option you mean. Please choose one, or ask a new question.':
        'Jeg forstod ikke, hvilken mulighed du mener. Vælg en, eller stil et nyt spørgsmål.',
    'I could not find an answer to that.': 'Jeg kunne ikke finde et svar på det.',
    'The answer above already covers this.': 'Svaret ovenfor dækker allerede dette.',
    'The answer above is the closest the FAQ has. It does not say more about this. For questions about '
    'your own case, use the contact options published on SU.dk.':
        'Svaret ovenfor er det nærmeste, FAQ’en har. Den siger ikke mere om dette. Ved spørgsmål om '
        'din egen sag skal du bruge kontaktmulighederne på SU.dk.',
    'The FAQ search did not return a usable result. Please try again.':
        'FAQ-søgningen gav ikke et brugbart resultat. Prøv igen.',
    'The FAQ search is temporarily unavailable.': 'FAQ-søgningen er midlertidigt utilgængelig.',
    'The answer check is temporarily unavailable. Please try again.':
        'Kontrollen af svaret er midlertidigt utilgængelig. Prøv igen.',
    'I am having trouble interpreting questions right now. Please try again.':
        'Jeg har problemer med at forstå spørgsmål lige nu. Prøv igen.',
    'Personal assistance is currently unavailable.': 'Personlig hjælp er ikke tilgængelig lige nu.',
    'Thank you. You can ask another question at any time.':
        'Tak. Du kan altid stille et nyt spørgsmål.',
    'Thank you for your questions. You can come back and ask another question at any time.':
        'Tak for dine spørgsmål. Du kan altid vende tilbage og stille et nyt spørgsmål.',
    'That is outside what I can help with here. I answer questions about handicaptillæg, the SU '
    'disability supplement: eligibility, your impairment and ability to work, medical documentation, '
    'applying and decisions, and payments. Try asking about one of those.':
        'Det ligger uden for det, jeg kan hjælpe med her. Jeg besvarer spørgsmål om handicaptillæg til SU: '
        'betingelserne, din funktionsnedsættelse og arbejdsevne, lægelig dokumentation, ansøgning og '
        'afgørelser samt udbetalinger. Prøv at spørge om et af disse emner.',
}
_ENGLISH_UI = {value: key for key, value in _DANISH_UI.items()}


def _ui_text(value, language):
    if not isinstance(value, str):
        return value
    mapping = _DANISH_UI if language == 'da' else _ENGLISH_UI
    if value in mapping:
        return mapping[value]
    # Some DCR outcome descriptions wrap one fixed host sentence in a paragraph.
    # Exact wrappers only; arbitrary HTML is never stripped or rewritten.
    if value.startswith('<p>') and value.endswith('</p>') and value[3:-4] in mapping:
        return '<p>' + mapping[value[3:-4]] + '</p>'
    return value


def _localize_prompt(prompt, language, option_key):
    if not isinstance(prompt, dict):
        return
    prompt['text'] = _ui_text(prompt.get('text', ''), language)
    kind = prompt.get('kind')
    for choice in prompt.get(option_key, []):
        if not isinstance(choice, dict):
            continue
        value = str(choice.get('value'))
        # FAQ IDs always label canonical catalogue questions. Clarification
        # excerpts stay verbatim, except the host's explicit escape option.
        allowed = (value == 'none'
                   or kind in ('confirm', 'scope_check')
                   or (kind == 'determination' and value in ('true', 'false')))
        if allowed and 'label' in choice:
            choice['label'] = _ui_text(choice['label'], language)


def localize_result(state, result):
    """Localize fixed conversation chrome while preserving the displayed contract.

    Stored prompt labels change with their rendered counterparts. Their stable
    DCR values and server-held clarification queries never change. Mapped FAQ
    text, determination result text, citations and form state are untouched.
    """
    if not isinstance(result, dict):
        return result
    language = state.get('conversation_language', 'en')
    if result.get('status') != 'answer' and 'response' in result:
        result['response'] = _ui_text(result['response'], language)
    if 'follow_up' in result:
        result['follow_up'] = _ui_text(result['follow_up'], language)
    for action in result.get('actions', []):
        if isinstance(action, dict) and 'label' in action:
            action['label'] = _ui_text(action['label'], language)
    displayed = result.get('prompt')
    if isinstance(displayed, dict):
        _localize_prompt(displayed, language, 'options')
        stored = state.get('retrieval_prompt')
        if isinstance(stored, dict) and stored.get('id') == displayed.get('id'):
            _localize_prompt(stored, language, 'choices')
            # A response prompt can omit its kind; use the stored kind so both
            # surfaces always render the labels supplied to typed interpretation.
            displayed['text'] = stored.get('text', displayed.get('text', ''))
            by_value = {str(c['value']): c.get('label', '') for c in stored.get('choices', [])}
            for option in displayed.get('options', []):
                if str(option.get('value')) in by_value:
                    option['label'] = by_value[str(option['value'])]
    issued = state.get('application_match')
    if (isinstance(issued, dict) and issued.get('id') == result.get('match_id')
            and 'response' in result):
        issued['text'] = result['response']
    return result


def localize_turn(fn):
    """Wrap a chat/Help boundary after its business logic and tracing decorators."""
    from functools import wraps
    @wraps(fn)
    def wrapped(state, *args, **kwargs):
        return localize_result(state, fn(state, *args, **kwargs))
    return wrapped
