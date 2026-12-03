"""Shared helpers for DCR event groups and API choice catalogues."""
import re


class StateError(ValueError):
    pass


def groups(event):
    result = set()
    # /simulation/.../event serializes XML groups as tags; other endpoints
    # expose groups. Both are raw API metadata, never XML-derived.
    for field in ('groups', 'tags'):
        value = event.get(field, '')
        result.update(re.split(r'[,;\s]+', value) if isinstance(value, str) else (value or []))
    return result


def is_faq(payload):
    return any(groups(e) & {'GlobalInterpreter', 'FAQTopicMenu', 'FAQAnswer', 'FAQHome'}
               for e in (payload or {}).get('events', []))


def choices(event):
    """Decode the repository's Label (value), Label (value) wire representation."""
    raw = event.get('choiceValues', '')
    if not isinstance(raw, str) or not raw.strip():
        raise StateError('Missing API choice catalogue')
    # Non-greedy label permits parentheses inside question labels. The final
    # parentheses immediately before a separator delimit the machine value.
    pattern = re.compile(r'\s*(.*?)\s+\(([^()]*)\)(?:,\s*|$)', re.DOTALL)
    result, pos = [], 0
    for match in pattern.finditer(raw):
        if match.start() != pos or not match[1].strip() or not match[2]:
            raise StateError('Malformed API choices')
        result.append({'event_id': event['id'], 'value': match[2], 'question': match[1].strip(),
                       'candidate_key': f"{event['id']}:{match[2]}"})
        pos = match.end()
    if pos != len(raw) or not result or len({c['candidate_key'] for c in result}) != len(result):
        raise StateError('Malformed or duplicate API choices')
    return result


