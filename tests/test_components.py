"""Unit checks: rule-based parsing, RAG, LangGraph interrupt, fine-tuning JSONL."""
from __future__ import annotations

import json
from pathlib import Path

from conftest import ALL_VISITS
from langgraph.types import Command

from voice_agent.agents import rules
from voice_agent.graph import build_graph
from voice_agent.rag.qa import answer_question
from voice_agent.schemas import VisitDetails

ROOT = Path(__file__).resolve().parent.parent


def test_slot_parsing_hindi_hinglish_english():
    assert rules.parse_slot("सुबह 9 से 11 ठीक है") == ("S1", "firm")
    assert rules.parse_slot("Subah 9 baje aa jao") == ("S1", "firm")
    assert rules.parse_slot("Come sometime after lunch, maybe") == ("afternoon", "tentative")
    assert rules.parse_slot("4 to 6 is fine") == ("S4", "firm")
    assert rules.parse_slot("shaam ko") == ("evening", "firm")
    assert rules.parse_slot("I don't know") == ("unclear", "none")


def test_menu_speech():
    assert rules.parse_menu_speech({"speech": "Do not call me again"}).intent == "opt_out"
    assert rules.parse_menu_speech({"speech": "mujhe call mat karna"}).intent == "opt_out"
    assert rules.parse_menu_speech({"speech": "haan theek hai"}).intent == "confirm"


def test_short_keywords_match_whole_words():
    d = rules.extract_details({"replies_list": ["The washing machine is leaking"], "language": "en"})
    assert d.appliance == "washing_machine"          # "ac" inside "machine" must not count as AC


def test_rag_found_and_not_found():
    assert answer_question("What is the visit charge?")["found"] is True
    assert "299" in answer_question("What is the visit charge?")["answer"]
    miss = answer_question("How much will the repair cost?")
    assert miss["found"] is False and "don't have that information" in miss["answer"]


def test_graph_pauses_at_human_handoff(ctx):
    """The handoff node really interrupts the graph; it continues only after Command(resume=...)."""
    graph = build_graph()
    cfg = {"configurable": {"thread_id": "interrupt-test"}}
    state = {"run_id": "i", "visit_date": str(ctx.visit_date), "queue": ["V06"], "outcomes": [], "build_schedule": True}
    first = graph.invoke(state, cfg, context=ctx)
    assert first["__interrupt__"][0].value["priority"] == "urgent"
    assert graph.get_state(cfg).next == ("human_handoff",)
    done = graph.invoke(Command(resume={"by": "test", "action": "dispatch"}), cfg, context=ctx)
    assert done["outcomes"][0]["handoff"]["human_response"] == {"by": "test", "action": "dispatch"}
    assert done["schedule"]


def test_finetune_jsonl_matches_schema():
    lines = (ROOT / "data" / "finetune.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 10
    langs = set()
    for line in lines:
        ex = json.loads(line)
        roles = [m["role"] for m in ex["messages"]]
        assert roles == ["system", "user", "assistant"]
        d = VisitDetails.model_validate_json(ex["messages"][2]["content"])
        langs.add(d.language)
    assert {"en", "hi", "hinglish"} <= langs


def test_all_visits_are_called_once(day):
    assert sorted(day["by_visit"]) == ALL_VISITS
