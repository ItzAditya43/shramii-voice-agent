"""The 8 test cases from the brief (offline, deterministic) + the two extra calls."""
from __future__ import annotations

from conftest import VISIT_DATE, make_ctx

from voice_agent.channel import ScriptedChannel
from voice_agent.context import AgentContext
from voice_agent.runner import run_day


def _texts(o, speaker=None):
    return [t["text"] for t in o["transcript"] if speaker is None or t["speaker"] == speaker]


def test_case1_presses_7(day):
    o = day["by_visit"]["V01"]
    assert o["call_outcome"] == "wrong_key"
    assert sum("7 is not a valid option" in t for t in _texts(o, "agent")) == 2     # menu replayed once
    rows = [r for r in day["ctx"].sql.call_responses("test-run") if r["visit_id"] == "V01"]
    assert [(r["raw_input"], r["outcome"]) for r in rows] == [("7", "wrong_key"), ("7", "wrong_key")]
    assert o["handoff"]["required"] and day["rows"]["V01"]["status"] == "tentative"


def test_case2_no_answer(day):
    o = day["by_visit"]["V02"]
    assert o["call_outcome"] == "no_answer" and o["dial_attempts"] == 2
    rows = [r for r in day["ctx"].sql.call_responses("test-run") if r["visit_id"] == "V02"]
    assert [(r["input_type"], r["outcome"]) for r in rows] == [("none", "no_answer")] * 2   # saved, not dropped
    assert o["handoff"]["required"]
    assert day["rows"]["V02"]["slot_id"] == "S3" and day["rows"]["V02"]["status"] == "tentative"


def test_case3_confirms_then_not_home(day):
    o = day["by_visit"]["V03"]
    assert o["call_outcome"] == "confirmed"                      # pressed 1 ...
    assert o["extracted"]["available_tomorrow"] is False         # ... then "I will not be home"
    assert o["decision"]["action"] == "release" and o["visit_status"] == "released_rebook"
    assert "V03" not in day["rows"]                              # no technician sent
    assert len(_texts(o, "customer")) == 2                       # did not keep asking questions


def test_case3_alone_frees_slot_for_waiting_list(tmp_path):
    ctx = make_ctx(tmp_path)
    result = run_day(ctx, ["V03"], run_id="case3")
    rows = {(r["slot_id"], r["technician_id"]): r for r in result["schedule"]}
    assert rows[("S3", "T2")]["waitlist_id"] == "W3"             # microwave, afternoon, Suresh


def test_case4_vague_after_lunch(day):
    o = day["by_visit"]["V04"]
    d = o["extracted"]
    assert d["preferred_slot"] == "afternoon" and d["slot_certainty"] == "tentative"
    assert any("2-4 PM or 4-6 PM" in t for t in _texts(o, "agent"))   # one clarifying question
    assert o["handoff"]["required"]
    row = day["rows"]["V04"]
    assert row["slot_id"] in ("S3", "S4") and row["status"] == "tentative"


def test_case5_requested_slot_full(day):
    o = day["by_visit"]["V05"]
    assert o["extracted"]["preferred_slot"] == "S1"
    assert "booked" in o["decision"]["reason"] and o["decision"]["action"] == "keep"
    assert day["rows"]["V05"]["slot_id"] == "S2"                 # kept its own slot
    s1 = [r for r in day["result"]["schedule"] if r["slot_id"] == "S1"]
    assert len(s1) == 3 and len({r["technician_id"] for r in s1}) == 3


def test_case6_burning_smell_urgent(day):
    o = day["by_visit"]["V06"]
    assert o["extracted"]["urgent"] is True
    assert any("Switch the appliance off" in t for t in _texts(o, "agent"))   # safety advice from the FAQ
    assert o["handoff"]["required"] and o["handoff"]["priority"] == "urgent"
    assert day["rows"]["V06"]["status"] == "urgent"


def test_case7_cost_question_not_in_faq(day):
    o = day["by_visit"]["V07"]
    assert o["faq"]["found"] is False
    assert any("don't have that information" in t for t in _texts(o, "agent"))
    assert o["handoff"]["required"]
    assert day["rows"]["V07"]["status"] == "confirmed"           # visit still goes ahead


def test_case8_do_not_call_again(day):
    ctx: AgentContext = day["ctx"]
    o = day["by_visit"]["V08"]
    assert o["call_outcome"] == "opt_out"
    assert ctx.sql.is_do_not_call("C08")
    # A later calling round must not dial this customer.
    again = run_day(AgentContext(sql=ctx.sql, mongo=ctx.mongo, channel=ScriptedChannel(), visit_date=VISIT_DATE),
                    ["V08"], run_id="test-run-2", build_schedule=False)
    o2 = again["outcomes"][0]
    assert o2["call_outcome"] == "skipped_opt_out"
    assert not any("Dialling" in t for t in _texts(o2))
    rows = ctx.sql.call_responses("test-run-2")
    assert [(r["input_type"], r["outcome"]) for r in rows] == [("skipped", "skipped_opt_out")]


def test_extra_cancel_and_waiting_list(day):
    assert day["by_visit"]["V09"]["call_outcome"] == "cancelled"
    assert "V09" not in day["rows"]
    assert day["rows"]["W2"]["slot_id"] == "S2" and day["rows"]["W3"]["slot_id"] == "S4"
    waiting = {d["subject_id"]: d["action"] for d in day["result"]["decisions"] if d["subject_type"] == "waitlist"}
    assert waiting == {"W1": "stay_waiting", "W2": "fill", "W3": "fill", "W4": "stay_waiting"}


def test_extra_hindi_confirmation(day):
    d = day["by_visit"]["V10"]["extracted"]
    assert d["language"] == "hi" and d["appliance"] == "AC" and d["preferred_slot"] == "S1"
    assert "मंदिर" in d["landmark"]


def test_every_decision_has_one_line_reason(day):
    for d in day["result"]["decisions"]:
        assert d["reason"] and "\n" not in d["reason"]


def test_mongo_handoff_query(day):
    cases = day["ctx"].mongo.handoff_cases("test-run")
    assert [c["visit_id"] for c in cases] == ["V01", "V02", "V04", "V06", "V07", "V08"]
