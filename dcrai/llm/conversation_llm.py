"""Structured conversation interpretation; never decides DCR events or answers."""
from dcrai import prompts
from dcrai.llm import retrieval_llm

def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


V3_INTENTS = ('new_question', 'follow_up', 'clarification_reply', 'correction', 'topic_switch',
              'handover_request', 'end_conversation', 'other')
V3_SCOPES = ('in_scope', 'out_of_scope', 'uncertain')
V3_SEARCH = ('search_original', 'search_resolved', 'clarify', 'no_search')
V3_SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'required': ['intent', 'scope', 'search_behavior', 'resolved_question', 'context_references',
                 'clarification', 'clarification_options', 'clarification_queries', 'prompt_reply_value', 'thread_update', 'language'],
    'properties': {
        'intent': {'type': 'string', 'enum': list(V3_INTENTS)},
        'scope': {'type': 'string', 'enum': list(V3_SCOPES)},
        'search_behavior': {'type': 'string', 'enum': list(V3_SEARCH)},
        'resolved_question': {'type': ['string', 'null']},
        'context_references': {'type': 'array', 'items': {'type': 'string'}},
        'clarification': {'type': ['string', 'null']},
        'clarification_options': {'type': 'array', 'items': {'type': 'string'}},
        'clarification_queries': {'type': 'array', 'items': {'type': 'string'}},
        'prompt_reply_value': {'type': ['string', 'null']},
        'language': {'type': 'string', 'enum': ['en', 'da']},
        'thread_update': {
            'type': 'object', 'additionalProperties': False,
            'required': ['topic', 'subject', 'qualifiers', 'unresolved_aspects'],
            'properties': {
                'topic': {'type': ['string', 'null']},
                'subject': {'type': ['string', 'null']},
                'qualifiers': {'type': 'array', 'items': {'type': 'string'}},
                'unresolved_aspects': {'type': 'array', 'items': {'type': 'string'}},
            },
        },
    },
}


def interpret_v3(message, context, client=None, settings=None):
    """Validate the experimental contract, including semantic cross-field constraints.

    Validation establishes a bounded proposal; it cannot establish that a model's
    scope or linguistic judgment is correct. No DCR event is executed here.
    """
    numbered = dict(context)
    numbered['turns'] = [dict(item, reference_id=item.get('reference_id', f'turn_{i}'))
                         for i, item in enumerate(context.get('turns', []))]
    numbered['recent_topics'] = [dict(item, reference_id=item.get('reference_id', f'topic_{i}'))
                                for i, item in enumerate(context.get('recent_topics', []))]
    identifiers = [item['reference_id'] for item in numbered['turns'] + numbered['recent_topics']]
    identifiers += [key for key in ('field', 'pending_clarification', 'active_thread', 'prompt') if context.get(key)]
    identifiers += ['current_message']
    reply_values = [str(choice['value']) for choice in (context.get('prompt') or {}).get('choices', [])]
    required = list(V3_SCHEMA['required']) + ['correction_scope']
    properties = dict(V3_SCHEMA['properties'], correction_scope={
        'type': ['string', 'null'], 'enum': ['subject_only', 'complete_request', None]})
    schema = dict(V3_SCHEMA, required=required, properties=dict(properties, context_references={
        'type': 'array', 'items': {'type': 'string', 'enum': identifiers}}, prompt_reply_value={
        'type': ['string', 'null'], 'enum': reply_values + [None]}))
    return retrieval_llm._structured(
        'conversation_turn_v3', prompts.get('conversation/interpret_v3_reliability'),
        {'message': message, 'context': numbered}, schema, client, settings, max_attempts=2,
        validator=lambda raw: _validate_v3(raw, message, context, identifiers, reply_values))


def _validate_v3(raw, message, context, identifiers, reply_values):
    """Validate a proposal before it can be committed or counted as a successful call."""
    def invalid():
        raise retrieval_llm.LLMError('Invalid conversation interpretation')
    required = set(V3_SCHEMA['required']) | {'correction_scope'}
    if not isinstance(raw, dict) or set(raw) != required:
        invalid()
    for key, allowed in (('intent', V3_INTENTS), ('scope', V3_SCOPES),
                         ('search_behavior', V3_SEARCH), ('language', ('en', 'da'))):
        if raw.get(key) not in allowed:
            invalid()
    refs = raw['context_references']
    if not isinstance(refs, list) or len(refs) > 8 or any(not isinstance(r, str) or r not in identifiers for r in refs):
        invalid()
    result = dict(raw, schema_version='conversation.v3.1',
                  context_references=list(dict.fromkeys(refs)))
    correction_scope = raw['correction_scope']
    if correction_scope not in (None, 'subject_only', 'complete_request'):
        invalid()
    if raw['intent'] != 'correction' and correction_scope is not None:
        invalid()
    # Only an explicit, complete current question can supersede an earlier
    # unresolved request. Never clear it using a proposed inherited rewrite.
    if correction_scope == 'complete_request' and (
            raw['intent'] != 'correction' or raw['scope'] != 'in_scope'
            or raw['search_behavior'] != 'search_original' or 'current_message' not in refs):
        invalid()
    if raw['prompt_reply_value'] is not None and raw['prompt_reply_value'] not in reply_values:
        invalid()
    if raw['prompt_reply_value'] is not None and raw['intent'] != 'clarification_reply':
        invalid()
    for key in ('resolved_question', 'clarification'):
        value = raw[key]
        if value is not None and (not isinstance(value, str) or not value.strip() or len(value) > 500):
            invalid()
        result[key] = value.strip() if value is not None else None
    visible = list(_strings(context)) + [message]
    options = raw['clarification_options']
    if not isinstance(options, list) or len(options) > 6 or any(
        not isinstance(option, str) or not option.strip() or len(option) > 300 for option in options
    ):
        invalid()
    # Free-text clarification remains available when paraphrased options cannot
    # be verified against actual displayed context.
    result['clarification_options'] = list(dict.fromkeys(option.strip() for option in options
        if any(option.strip().casefold() in text.casefold() for text in visible)))
    queries = raw['clarification_queries']
    if not isinstance(queries, list) or len(queries) != len(options) or any(
        not isinstance(query, str) or not query.strip() or len(query) > 500 for query in queries
    ):
        invalid()
    result['clarification_queries'] = {label.strip(): query.strip() for label, query in zip(options, queries)
                                       if label.strip() in result['clarification_options']}
    update = raw['thread_update']
    if not isinstance(update, dict) or set(update) != {'topic', 'subject', 'qualifiers', 'unresolved_aspects'}:
        invalid()
    clean = {}
    grounding_texts = ([message] if raw.get('correction_scope') == 'complete_request'
                       else visible)
    for key in ('topic', 'subject'):
        value = update[key]
        if value is not None and (not isinstance(value, str) or not value.strip() or len(value) > 300):
            invalid()
        clean[key] = (value.strip() if value and any(value.strip().casefold() in text.casefold()
                                                    for text in grounding_texts) else None)
    for key in ('qualifiers', 'unresolved_aspects'):
        values = update[key]
        if not isinstance(values, list) or len(values) > 4 or any(
            not isinstance(value, str) or not value.strip() or len(value) > 200 for value in values
        ):
            invalid()
        clean[key] = list(dict.fromkeys(value.strip() for value in values))
    result['thread_update'] = clean
    if raw.get('correction_scope') == 'complete_request':
        clean['unresolved_aspects'] = []
    behavior = result['search_behavior']
    if behavior == 'clarify':
        if not result['clarification'] or result['resolved_question']:
            invalid()
    elif result['clarification'] or options:
        invalid()
    if behavior == 'search_resolved' and not result['resolved_question']:
        invalid()
    if behavior == 'search_original':
        # A standalone query is always searched verbatim, never silently rewritten.
        result['resolved_question'] = message
    if behavior == 'no_search' and result['resolved_question']:
        invalid()
    # An in-scope question/task must either be searched or clarified. Accepting
    # this contradiction would turn it into a generic rephrase response and
    # discard the model's own classification. The structured caller retries
    # contract failures within its existing reliability budget.
    if (result['scope'] == 'in_scope' and behavior == 'no_search'
            and result['intent'] in ('new_question', 'follow_up', 'correction', 'topic_switch')):
        invalid()
    if result['scope'] != 'in_scope' and behavior in ('search_original', 'search_resolved'):
        invalid()
    if result['intent'] in ('handover_request', 'end_conversation') and behavior != 'no_search':
        invalid()
    if behavior == 'search_resolved' and not refs:
        invalid()
    return result
