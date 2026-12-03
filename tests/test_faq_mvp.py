import unittest
import xml.etree.ElementTree as ET
from pathlib import Path



ROOT = Path(__file__).resolve().parents[1]
GRAPH = ROOT / "xml graphs/SU_handicaptillaeg_FAQ_MVP.xml"
SELECTOR = "FAQ_SelectQuestion"
FORM = "Form0"


def event_payload(
    event_id,
    *,
    label="",
    description="",
    data_type="",
    choices="",
    included=True,
    enabled=True,
    pending=False,
    executed=False,
):
    return {
        "id": event_id,
        "label": label or event_id,
        "description": description,
        "dataType": data_type,
        "choiceValues": choices,
        "included": included,
        "enabled": enabled,
        "pending": pending,
        "executed": executed,
        "IsProductive": False,
    }


class FAQGraphStructureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = ET.parse(GRAPH).getroot()
        cls.events = cls.root.findall("./specification/resources/events//event")
        cls.by_id = {event.get("id"): event for event in cls.events}
        cls.expressions = {
            expression.get("id"): expression.get("value")
            for expression in cls.root.findall(
                "./specification/resources/expressions/expression"
            )
        }

    def test_flat_graph_has_five_topics_and_global_catalogue(self):
        self.assertEqual(len(self.events), 30)
        self.assertFalse(any(e.get('type') for e in self.events))
        self.assertEqual(len([e for e in self.events if e.get('id').startswith('FAQ_Menu_')]), 5)
        self.assertEqual(len(self.by_id['FAQ_GlobalQuestion'].findall('./custom/eventData/dictionary/item')), 17)

    def test_home_is_initial_pending_and_all_events_reusable(self):
        included = {e.get('id') for e in self.root.findall('./runtime/marking/included/event')}
        pending = {e.get('id') for e in self.root.findall('./runtime/marking/pendingResponses/event')}
        self.assertEqual(included, set(self.by_id))
        self.assertEqual(pending, {'FAQ_Home'})
        self.assertFalse(self.root.findall('./specification/constraints/excludes/*'))

    def test_global_routes_clear_menus_and_return_to_topic(self):
        responses = self.root.findall('./specification/constraints/responses/response')
        cancellations = self.root.findall('./specification/constraints/coresponses/coresponse')
        for number in range(1,18):
            answer = f'FAQ_Answer_{number}'
            route = next(r for r in responses if r.get('sourceId') == 'FAQ_GlobalQuestion' and r.get('targetId') == answer)
            self.assertEqual(self.expressions[route.get('expressionId')], f'FAQ_GlobalQuestion = {number}')
            back = next(r for r in responses if r.get('sourceId') == answer)
            self.assertTrue(back.get('targetId').startswith('FAQ_Menu_'))
        self.assertEqual({r.get('targetId') for r in cancellations if r.get('sourceId') == 'FAQ_GlobalQuestion'},
                         {'FAQ_Home'} | {f'FAQ_Menu_{i}' for i in range(1,6)} | {f'FAQ_Explored_{i}' for i in range(1,6)})

    def test_answer_text_and_sources_live_in_the_dcr_event(self):
        for number in range(1, 18):
            answer = self.by_id[f"FAQ_Answer_{number}"]
            description = answer.findtext("./custom/eventDescription") or ""
            purpose = answer.findtext("./custom/purpose") or ""
            self.assertTrue(description.startswith("<p>"))
            self.assertTrue(purpose)
            self.assertNotIn("undefined", description.lower())

    def test_cross_scope_relations_have_qualified_links(self):
        parents = {}

        def visit(parent, path=()):
            for event in parent.findall("event"):
                event_id = event.get("id")
                parents[event_id] = path
                visit(event, path + (event_id,))

        visit(self.root.find("./specification/resources/events"))
        for section in self.root.findall("./specification/constraints/*"):
            for relation in section:
                source = relation.get("sourceId")
                target = relation.get("targetId")
                if parents[source] != parents[target]:
                    self.assertTrue(relation.get("link"), (source, target))

    def test_api_marker_metadata(self):
        for id, event in self.by_id.items():
            groups = {g.text for g in event.findall('./custom/groups/group')}
            if id.startswith('FAQ_Answer_'):
                self.assertIn('FAQAnswer',groups)
            elif id.startswith('FAQ_Menu_'):
                self.assertIn('FAQTopicMenu',groups)
        self.assertIn('FallbackContact',{g.text for g in self.by_id['FAQ_Answer_17'].findall('./custom/groups/group')})
