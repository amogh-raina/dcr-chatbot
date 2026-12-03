"""Offline scoring utilities for the historical composed-query experiment."""
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parent
GRAPH = ROOT / "xml graphs" / "SU_handicaptillaeg_FAQ_Retrieval_Clean_NoEffect.xml"


def field_labels(graph=GRAPH):
    root = ET.parse(graph).getroot()
    return {m.get("eventId"): m.get("labelId") for m in root.iter("labelMapping")}


def field_links(graph=GRAPH):
    """HelpFAQ ids per event, as the host reads them from the event's tags."""
    root = ET.parse(graph).getroot()
    out = {}
    for e in root.iter("event"):
        groups = [g.text or "" for g in e.findall("custom/groups/group")]
        if groups:
            out[e.get("id")] = [g.split(":", 1)[1] for g in groups if g.startswith("HelpFAQ:")]
    return out


def compose(case, labels):
    return f"{labels[case['target']]} {case['message']}"


def shown(ranked, settings, decide):
    """What the applicant sees for one search: (decision, [ids shown])."""
    decision = decide([s for _, s in ranked], settings.single, settings.minimum, settings.margin)
    ids = [ranked[0][0]] if decision == "single_match" else \
        [rid for rid, _ in ranked[:settings.maximum]] if decision == "clarify_match" else []
    return decision, ids


def score(decision, ids, expected):
    hit = bool(set(ids) & set(expected))
    top1 = bool(ids) and ids[0] in expected
    return dict(hit=hit, top1=top1, single_wrong=decision == "single_match" and not top1, none=not ids)


def run_case(case, retrieve, labels, links, settings, decide):
    typed_ranked = retrieve(case["message"])
    comp_ranked = retrieve(compose(case, labels))
    typed, comp = shown(typed_ranked, settings, decide), shown(comp_ranked, settings, decide)
    linked = set(links.get(case["target"], []))
    use_typed = bool(set(typed[1]) & linked)
    app = (typed, typed_ranked) if use_typed else (comp, comp_ranked)
    return dict(typed=(typed, typed_ranked), composed=(comp, comp_ranked), app=app,
                note="" if use_typed else "composed")
