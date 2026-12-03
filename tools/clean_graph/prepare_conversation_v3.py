#!/usr/bin/env python3
"""Prepare a separate V3 graph policy copy; does not import or activate anything.

Only FAQ_Triage/custom/eventDescription changes. All events, choice values,
relations, application fields and initial marking are preserved. Portal import,
effect attachment and live enabled-state checks remain deployment steps.
"""
import argparse
from pathlib import Path
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'xml graphs' / 'SU_handicaptillaeg_FAQ_Retrieval_Clean_NoEffect.xml'
OUTPUT = ROOT / 'xml graphs' / 'SU_handicaptillaeg_FAQ_Retrieval_Clean_NoEffect_ConversationV3.xml'
POLICY = (
    '<p>conversation_host_mapping_v3. The application validates the shared conversation interpretation '
    'before proposing one of the existing process choices. DCR remains the authority for enabled events, '
    'search admission, pending obligations, answers and navigation.</p>'
    '<p>1: An in-scope question; permits the appropriate FAQ or Help search only when the process enables it. '
    '2: A reply matched to the actual displayed prompt. 4: End the conversation. 5: Outside the FAQ scope.</p>'
    '<p>This event is a process gate. Language interpretation, reference clarification and standalone '
    'question resolution belong to the versioned host interpreter. They do not write application facts or '
    'override disabled events. An uncertain reference or unavailable interpreter must not start retrieval. '
    'The host never starts the application from this gate.</p>'
)


def prepare(source=SOURCE, output=OUTPUT):
    source, output = Path(source), Path(output)
    if source.resolve() == output.resolve():
        raise ValueError('Keep the source graph unchanged')
    tree = ET.parse(source)
    root = tree.getroot()
    events = root.findall('./specification/resources/events//event')
    triage = [event for event in events if event.get('id') == 'FAQ_Triage']
    if len(triage) != 1:
        raise ValueError('Expected exactly one FAQ_Triage resource event')
    # Work only from a credential-free NoEffect source, never a Portal export.
    if any((element.text or '').strip() for event in events
           for element in event.findall('./custom/eventType')):
        raise ValueError('Use the credential-free NoEffect source graph')
    if any(event.findall('./custom/eventTypeData/parameter') for event in events):
        raise ValueError('Refusing a source with effect parameter values')
    description = triage[0].find('./custom/eventDescription')
    if description is None:
        raise ValueError('Missing triage description')
    previous = description.text
    before = ET.tostring(root)
    description.text = POLICY
    result_tree = ET.tostring(root)
    # Assert the complete parsed tree is otherwise identical before writing.
    description.text = previous
    if ET.tostring(root) != before:
        raise ValueError('Unexpected graph mutation')
    original = source.read_text(encoding='utf-8')
    old_text, new_text = escape(previous or ''), escape(POLICY)
    needle = '<eventDescription>' + old_text + '</eventDescription>'
    if original.count(needle) != 1:
        raise ValueError('Could not identify the exact source description')
    result = original.replace(needle, '<eventDescription>' + new_text + '</eventDescription>', 1)
    if ET.tostring(ET.fromstring(result)) != result_tree:
        raise ValueError('Unexpected serialization change')
    output.write_text(result, encoding='utf-8')
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=SOURCE)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    args = parser.parse_args()
    print(prepare(args.source, args.output))


if __name__ == '__main__':
    main()
