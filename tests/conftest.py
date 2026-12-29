"""Shared fixtures: offline LLM (rule-based, deterministic), SQLite + in-memory Mongo, mock data seeded.

The same code paths run against PostgreSQL/MongoDB in normal runs; tests/test_real_databases.py
repeats the key checks there when docker compose is up.
"""
from __future__ import annotations

from datetime import date

import pytest

from voice_agent import llm
from voice_agent.channel import ScriptedChannel
from voice_agent.config import get_settings
from voice_agent.context import AgentContext
from voice_agent.db import MongoRepo, SqlRepo
from voice_agent.runner import run_day

VISIT_DATE = date(2026, 12, 31)
ALL_VISITS = ["V01", "V02", "V03", "V04", "V05", "V06", "V07", "V08", "V09", "V10"]


def make_ctx(tmp_path, name="t.sqlite") -> AgentContext:
    llm.configure(get_settings(provider="offline"))
    sql = SqlRepo.connect(f"sqlite:///{tmp_path / name}")
    sql.reset_and_seed(VISIT_DATE)
    mongo = MongoRepo.in_memory()
    return AgentContext(sql=sql, mongo=mongo, channel=ScriptedChannel(), visit_date=VISIT_DATE)


@pytest.fixture()
def ctx(tmp_path) -> AgentContext:
    return make_ctx(tmp_path)


@pytest.fixture(scope="module")
def day(tmp_path_factory):
    """All 10 calls + schedule, run once per test module."""
    c = make_ctx(tmp_path_factory.mktemp("day"))
    result = run_day(c, ALL_VISITS, run_id="test-run")
    return {"ctx": c, "result": result, "by_visit": {o["visit_id"]: o for o in result["outcomes"]},
            "rows": {(r["visit_id"] or r["waitlist_id"]): r for r in result["schedule"]}}
