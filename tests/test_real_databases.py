"""Same key checks against the real PostgreSQL + MongoDB from docker compose (skipped if not running).

Uses separate databases (shramii_test) so it never touches the demo data.
"""
from __future__ import annotations

import pytest
from conftest import ALL_VISITS, VISIT_DATE
from sqlalchemy import create_engine, text

from voice_agent import llm
from voice_agent.channel import ScriptedChannel
from voice_agent.config import get_settings
from voice_agent.context import AgentContext
from voice_agent.db import DoubleBookingError, MongoRepo, SqlRepo
from voice_agent.runner import run_day


@pytest.fixture(scope="module")
def real():
    s = get_settings()
    try:
        admin = create_engine(s.postgres_url, isolation_level="AUTOCOMMIT", connect_args={"connect_timeout": 2})
        with admin.connect() as c:
            if not c.execute(text("SELECT 1 FROM pg_database WHERE datname = 'shramii_test'")).scalar():
                c.execute(text("CREATE DATABASE shramii_test"))
        sql = SqlRepo.connect(s.postgres_url.rsplit("/", 1)[0] + "/shramii_test")
        mongo = MongoRepo.connect(s.mongo_url, "shramii_test")
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"real databases not reachable: {type(e).__name__}")
    llm.configure(get_settings(provider="offline"))
    sql.reset_and_seed(VISIT_DATE)
    mongo.reset()
    return sql, mongo


def test_postgres_unique_constraint_blocks_double_booking(real):
    sql, _ = real
    sql.clear_schedule(VISIT_DATE)
    sql.book(VISIT_DATE, "T1", "S1", visit_id="V06", status="confirmed", needs_human=False, reason="a", run_id="t")
    with pytest.raises(DoubleBookingError):
        sql.book(VISIT_DATE, "T1", "S1", visit_id="V01", status="confirmed", needs_human=False, reason="b", run_id="t")
    sql.clear_schedule(VISIT_DATE)


def test_full_day_on_real_databases(real):
    sql, mongo = real
    ctx = AgentContext(sql=sql, mongo=mongo, channel=ScriptedChannel(), visit_date=VISIT_DATE)
    result = run_day(ctx, ALL_VISITS, run_id="real-db-test")
    by_tech = sql.schedule_by_technician(VISIT_DATE)
    assert len(by_tech) == len(result["schedule"]) == 10
    assert [d["visit_id"] for d in mongo.handoff_cases("real-db-test")] == ["V01", "V02", "V04", "V06", "V07", "V08"]
    assert sql.is_do_not_call("C08")
