"""No double booking: enforced by the allocator and, independently, by the database."""
from __future__ import annotations

import random

import pytest
from conftest import VISIT_DATE

from voice_agent import mock_data
from voice_agent.agents.decision import allocate
from voice_agent.db import DoubleBookingError


def test_database_rejects_second_booking_of_same_slot(ctx):
    ctx.sql.book(VISIT_DATE, "T1", "S1", visit_id="V06", status="confirmed", needs_human=False, reason="first",
                 run_id="t")
    with pytest.raises(DoubleBookingError):
        ctx.sql.book(VISIT_DATE, "T1", "S1", visit_id="V01", status="confirmed", needs_human=False,
                     reason="second", run_id="t")
    # Same slot, different technician is fine.
    ctx.sql.book(VISIT_DATE, "T2", "S1", visit_id="V07", status="confirmed", needs_human=False, reason="ok", run_id="t")


def test_database_rejects_same_visit_twice(ctx):
    ctx.sql.book(VISIT_DATE, "T1", "S1", visit_id="V06", status="confirmed", needs_human=False, reason="a", run_id="t")
    with pytest.raises(DoubleBookingError):
        ctx.sql.book(VISIT_DATE, "T1", "S2", visit_id="V06", status="confirmed", needs_human=False, reason="b",
                     run_id="t")


def test_call_response_write_is_idempotent(ctx):
    assert ctx.sql.record_call_response("r", "V01", "C01", 1, "dtmf", "7", "wrong_key") is True
    assert ctx.sql.record_call_response("r", "V01", "C01", 1, "dtmf", "7", "wrong_key") is False   # retry = no-op
    assert len(ctx.sql.call_responses("r")) == 1


@pytest.mark.parametrize("seed", range(200))
def test_allocator_never_double_books(ctx, seed):
    """Random mixes of keep / move / release / hold decisions never put two jobs in one cell."""
    rnd = random.Random(seed)
    techs, visits, waitlist = (ctx.sql.technicians(), ctx.sql.visits(VISIT_DATE), ctx.sql.waiting_list(VISIT_DATE))
    windows = list(mock_data.WINDOWS)
    decisions = {}
    for v in visits:
        action = rnd.choice(["keep", "move", "release", "hold", None])
        if action:
            decisions[v["id"]] = dict(action=action, target_window=rnd.choice(windows), tentative=rnd.random() < .5,
                                      needs_human=False, priority="normal", reason="random")
    rows, _ = allocate(techs, visits, decisions, waitlist)
    cells = [(r["technician_id"], r["slot_id"]) for r in rows]
    assert len(cells) == len(set(cells))
    jobs = [r["visit_id"] or r["waitlist_id"] for r in rows]
    assert len(jobs) == len(set(jobs))
    shifts = {t["id"]: set(t["shift_slots"]) for t in techs}
    skills = {t["id"]: set(t["skills"]) for t in techs}
    apps = {v["id"]: v["appliance"] for v in visits} | {w["id"]: w["appliance"] for w in waitlist}
    for r in rows:
        assert r["slot_id"] in shifts[r["technician_id"]]                     # within shift
        assert apps[r["visit_id"] or r["waitlist_id"]] in skills[r["technician_id"]]   # right skill
    released = {vid for vid, d in decisions.items() if d["action"] == "release"}
    assert released.isdisjoint(jobs)
    # writing the schedule to the database must also succeed (UNIQUE constraints hold)
    ctx.sql.clear_schedule(VISIT_DATE)
    for r in rows:
        ctx.sql.book(VISIT_DATE, r["technician_id"], r["slot_id"], visit_id=r["visit_id"], waitlist_id=r["waitlist_id"],
                     status=r["status"], needs_human=r["needs_human"], reason=r["reason"], run_id="t")
