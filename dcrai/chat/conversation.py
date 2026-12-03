"""Bounded, process-local context for interpreting FAQ turns.

Instances belong to a single browser session. They are not an eligibility record or a
source of DCR state; callers record only text that the applicant actually saw.
"""
from dataclasses import dataclass, field
import time

from dcrai import registry
from dcrai.llm import conversation_llm

MAX_TURNS = 8
MAX_TEXT = 2000
MAX_CHOICES = 6


def _text(value, limit=MAX_TEXT):
    return str(value or '').strip()[:limit]


@dataclass
class ConversationState:
    turns: list = field(default_factory=list)
    pending_clarification: dict | None = None
    active_thread: dict = field(default_factory=dict)
    recent_topics: list = field(default_factory=list)
    _next_reference: int = field(default=0, repr=False)
    _next_topic_reference: int = field(default=0, repr=False)

    def _append(self, turn):
        turn['reference_id'] = f'turn_{self._next_reference}'
        self._next_reference += 1
        self.turns.append(turn)
        del self.turns[:-MAX_TURNS]

    def record_user(self, message):
        if message := _text(message):
            self._append({'role': 'user', 'text': message})

    def record_answer(self, question, answer, faq_id=None, citations=None):
        if answer := _text(answer):
            turn = {'role': 'assistant', 'question': _text(question), 'text': answer}
            if self.active_thread.get('resolved_question'):
                turn['resolved_question'] = self.active_thread['resolved_question']
            if faq_id:
                turn['faq_id'] = _text(faq_id, 200)
            if citations:
                items = citations if isinstance(citations, (list, tuple)) else [citations]
                turn['citations'] = [_text(item, 300) for item in items[:4] if _text(item, 300)]
            self._append(turn)

    def set_pending_clarification(self, question, choices=None):
        self.pending_clarification = {
            'question': _text(question),
            'choices': [_text(c, 300) for c in (choices or [])[:MAX_CHOICES] if _text(c, 300)],
            'expires_at': time.monotonic() + registry.get('PROMPT_TTL'),
        }

    def clear_pending_clarification(self):
        self.pending_clarification = None

    def clear(self):
        self.turns.clear()
        self.active_thread.clear()
        self.recent_topics.clear()
        self.clear_pending_clarification()

    def record_selection(self, label, value, prompt_id=None):
        """Record only the option actually selected from a displayed prompt."""
        self._append({'role': 'selection', 'text': _text(label, 500),
                      'value': _text(value, 200), 'prompt_id': _text(prompt_id, 200)})

    def context_v3(self):
        context = self.context()
        context['recent_topics'] = [dict(topic) for topic in self.recent_topics]
        return context

    def apply_interpretation_v3(self, message, result):
        """Commit conversation context only; callers separately consult DCR."""
        self.record_user(message)
        turn = self.turns[-1]
        turn['interpretation'] = {
            'intent': result['intent'], 'scope': result['scope'],
            'search_behavior': result['search_behavior'],
            'resolved_question': result.get('resolved_question'),
            'context_references': list(result.get('context_references') or []),
        }
        intent = result['intent']
        if intent == 'clarification_reply' and result.get('prompt_reply_value') is not None:
            return  # Preserve the actual pending prompt until its action succeeds.
        if result['scope'] == 'out_of_scope' and intent != 'end_conversation':
            return
        update = result.get('thread_update') or {}
        if intent in ('new_question', 'topic_switch'):
            if self.active_thread:
                summary = {key: self.active_thread[key] for key in
                           ('topic', 'subject', 'resolved_question', 'unresolved_aspects')
                           if self.active_thread.get(key)}
                if summary:
                    summary['reference_id'] = f'topic_{self._next_topic_reference}'
                    self._next_topic_reference += 1
                    self.recent_topics.append(summary)
                    del self.recent_topics[:-4]
            self.active_thread = {}
        if intent == 'correction':
            if (result.get('schema_version') == 'conversation.v3.1'
                    and result.get('correction_scope') == 'complete_request'):
                # A complete replacement abandons the old topic and unresolved
                # task; a subject-only correction retains that task instead.
                self.active_thread = {}
            self.active_thread.pop('subject', None)
            self.active_thread.pop('qualifiers', None)
            self.active_thread.pop('resolved_question', None)
            self.active_thread['last_correction'] = _text(message, 500)
        for key in ('topic', 'subject'):
            if update.get(key):
                self.active_thread[key] = _text(update[key], 300)
        self.active_thread['qualifiers'] = list(update.get('qualifiers') or [])[:4]
        self.active_thread['unresolved_aspects'] = list(update.get('unresolved_aspects') or [])[:4]
        self.active_thread['intent'] = intent
        self.active_thread['language'] = result['language']
        if result.get('resolved_question'):
            self.active_thread['resolved_question'] = _text(result['resolved_question'], 500)
        if result['search_behavior'] == 'clarify':
            self.set_pending_clarification(result['clarification'], result.get('clarification_options'))
            self.pending_clarification['unresolved_aspects'] = list(update.get('unresolved_aspects') or [])[:4]
            self.pending_clarification['queries'] = dict(result.get('clarification_queries') or {})
            self.pending_clarification['subject'] = self.active_thread.get('subject')
            self.pending_clarification['source_message'] = _text(message, 500)
        else:
            self.clear_pending_clarification()
        if intent == 'end_conversation':
            self.clear()

    def context(self):
        if self.pending_clarification and time.monotonic() >= self.pending_clarification['expires_at']:
            self.clear_pending_clarification()
        return {'turns': [dict(turn) for turn in self.turns],
                'active_thread': dict(self.active_thread),
                'pending_clarification': ({k: v for k, v in self.pending_clarification.items() if k != 'expires_at'}
                                          if self.pending_clarification else None)}


def interpret_turn_v3(message, state, field_context=None, prompt=None, client=None, settings=None,
                      scope_policy=None):
    """One shared interpretation stage for each experimental typed message.

    The optional comparator guard runs after the model, so it never creates a
    second interpretation path or skips the measured model call.
    """
    message = _text(message)
    context = state.context_v3()
    if scope_policy:
        context['scope_policy'] = _text(scope_policy, 6000)
    if isinstance(field_context, dict):
        context['field'] = {str(k)[:100]: _text(v, 500) for k, v in list(field_context.items())[:4]}
    elif field_context:
        context['field'] = _text(field_context, 500)
    if prompt:
        context['prompt'] = {'kind': _text(prompt.get('kind'), 100),
                             'text': _text(prompt.get('text')),
                             'choices': [{'value': _text(c.get('value'), 100), 'label': _text(c.get('label'), 300)}
                                         for c in prompt.get('choices', [])[:MAX_CHOICES + 1]]}
    result = conversation_llm.interpret_v3(message, context, client=client, settings=settings)
    # An unresolved question cannot be silently answered by changing its subject.
    # The reliability contract also permits an explicit, complete replacement
    # question. A subject change alone never resolves the unanswered aspect.
    pending = context.get('pending_clarification') or {}
    unresolved = pending.get('unresolved_aspects') or []
    complete_request = (result.get('schema_version') == 'conversation.v3.1'
                        and result.get('correction_scope') == 'complete_request')
    if result['intent'] == 'correction' and unresolved and not complete_request:
        result['thread_update']['unresolved_aspects'] = list(unresolved)
        if result['search_behavior'] != 'clarify':
            result['search_behavior'] = 'clarify'
            result['resolved_question'] = None
            result['clarification'] = ('Hvad vil du vide om det korrigerede emne?'
                                       if result['language'] == 'da'
                                       else 'What would you like to know about the corrected item?')
            result['clarification_options'] = []
            result['clarification_queries'] = {}
    return result
