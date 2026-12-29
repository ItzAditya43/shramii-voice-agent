"""Command line entry point.

    python -m voice_agent.run --all-cases                 # 10 calls (8 test cases + 2 extra), schedule, results files
    python -m voice_agent.run --case 4 --case 6           # only some test cases
    python -m voice_agent.run --interactive --visit V03   # you play the customer (and the human agent)
    python -m voice_agent.run --show-db                   # schema, schedule SQL query, Mongo doc + handoff query
Options: --provider groq|gemini|offline  --model NAME  --no-fallback  --date YYYY-MM-DD
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date, datetime, timedelta

from . import llm, mock_data
from .channel import ConsoleChannel, ScriptedChannel
from .config import get_settings
from .context import AgentContext
from .db import connect_repos
from .db.mongo_repo import HANDOFF_PROJECTION, HANDOFF_QUERY
from .results import print_run, write_results
from .runner import console_human, run_day


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m voice_agent.run", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--all-cases", action="store_true", help="run all 10 visits (8 test cases + 2 extra)")
    p.add_argument("--case", type=int, action="append", choices=sorted(mock_data.TEST_CASES), help="run one test case")
    p.add_argument("--interactive", action="store_true", help="play the customer yourself")
    p.add_argument("--visit", default="V03", help="visit to call in --interactive mode (V01-V10)")
    p.add_argument("--show-db", action="store_true", help="print schema, schedule query, Mongo doc and handoff query")
    p.add_argument("--provider", choices=["groq", "gemini", "offline"], help="override LLM_PROVIDER")
    p.add_argument("--model", help="override the model name for the chosen provider")
    p.add_argument("--no-fallback", action="store_true", help="fail instead of using the rule-based fallback")
    p.add_argument("--date", help="visit date (default: tomorrow)")
    p.add_argument("--no-reset", action="store_true", help="keep existing DB data instead of reseeding mock data")
    p.add_argument("--results-dir", default="results", help="where --all-cases writes its results")
    p.add_argument("-v", "--verbose", action="store_true")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if a.verbose else logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    if not (a.all_cases or a.case or a.interactive or a.show_db):
        p.print_help()
        return 2

    provider = a.provider or get_settings().provider
    model_override = {"groq_model": a.model} if provider == "groq" else {"gemini_model": a.model} if provider == "gemini" else {}
    settings = get_settings(provider=provider, llm_fallback=False if a.no_fallback else None,
                            **{k: v for k, v in model_override.items() if v})
    llm.configure(settings)
    visit_date = date.fromisoformat(a.date) if a.date else date.today() + timedelta(days=1)
    sql, mongo, notes = connect_repos(settings)
    print(f"LLM: {llm.provider_label()} | PostgreSQL: {sql.kind} | MongoDB: {mongo.kind} | visit date: {visit_date}")
    for n in notes:
        print(f"WARNING: {n}")

    if a.all_cases or a.case or a.interactive:
        if not a.no_reset:
            sql.reset_and_seed(visit_date)
            mongo.reset()
        run_id = f"run-{datetime.now():%Y%m%d-%H%M%S}-{settings.provider}"
        if a.interactive:
            ctx = AgentContext(sql=sql, mongo=mongo, channel=ConsoleChannel(), visit_date=visit_date)
            result = run_day(ctx, [a.visit], run_id=run_id, human=console_human, label=f"interactive-{a.visit}")
            print_run(result, sql, visit_date)
        else:
            cases = sorted(mock_data.TEST_CASES) if a.all_cases else sorted(set(a.case))
            visits = [mock_data.TEST_CASES[c]["visit_id"] for c in cases]
            if a.all_cases:
                visits += ["V09", "V10"]                     # extra: plain cancel + Hindi confirmation
            ctx = AgentContext(sql=sql, mongo=mongo, channel=ScriptedChannel(), visit_date=visit_date)
            label = "all-cases" if a.all_cases else "case-" + "-".join(map(str, cases))
            result = run_day(ctx, visits, run_id=run_id, label=label)
            print_run(result, sql, visit_date)
            recheck = None
            if "V08" in visits:
                # Test case 8, part 2: a later calling round must NOT call the opted-out customer.
                recheck = run_day(AgentContext(sql=sql, mongo=mongo, channel=ScriptedChannel(), visit_date=visit_date),
                                  ["V08"], run_id=run_id + "-recall", build_schedule=False, label="recall-check-V08")
                o = recheck["outcomes"][0]
                print(f"\nRe-call check for V08 (opted out): outcome = {o['call_outcome']} -> "
                      f"{o['transcript'][0]['text']}")
            if a.all_cases:
                paths = write_results(a.results_dir, result, recheck, sql, mongo, visit_date, settings, notes)
                print("\nResults written: " + ", ".join(paths))
            print(f"\nLLM path usage: {dict(llm.STATS) or 'no LLM steps'}")

    if a.show_db:
        show_db(sql, mongo, visit_date)
    return 0


def show_db(sql, mongo, visit_date: date) -> None:
    print("\n=== PostgreSQL schema (DDL) ===")
    print(sql.ddl())
    print(f"=== SQL: tomorrow's schedule by technician ({visit_date}) ===")
    from .db.sql_repo import SCHEDULE_QUERY
    print(SCHEDULE_QUERY)
    for r in sql.schedule_by_technician(visit_date):
        print(f"  {r['technician']:<7} {r['slot']} {str(r['starts'])[:5]}-{str(r['ends'])[:5]}  {r['job']:<4} "
              f"{r['customer']:<15} {r['appliance']:<16} {r['status']:<14} human={bool(r['needs_human'])}")
    doc = mongo.db.call_sessions.find_one({"visit_id": "V04"}, {"_id": 0}, sort=[("saved_at", -1)]) \
        or mongo.db.call_sessions.find_one({}, {"_id": 0})
    print("\n=== MongoDB: one saved call_sessions document ===")
    print(json.dumps(doc, indent=2, ensure_ascii=False, default=str) if doc else "(none yet: run --all-cases first)")
    print("\n=== MongoDB query: cases sent to a human ===")
    print(f"db.call_sessions.find({json.dumps(HANDOFF_QUERY)}, {json.dumps(HANDOFF_PROJECTION)})")
    for d in mongo.handoff_cases():
        print(f"  {d['visit_id']} {d['customer_name']:<15} {d['call_outcome']:<16} [{d['handoff']['priority']}] "
              f"{d['handoff']['reason']}")


def cli() -> int:
    try:
        return main()
    except KeyboardInterrupt:
        return 130
    except Exception as e:  # noqa: BLE001 - show a clean message; LangSmith records the failed run
        print(f"\nRUN FAILED: {type(e).__name__}: {str(e)[:400]}", file=sys.stderr)
        print("If LANGSMITH_TRACING=true, this run is in LangSmith as a failed (error) trace.", file=sys.stderr)
        return 1
    finally:
        from langchain_core.tracers.langchain import wait_for_all_tracers
        wait_for_all_tracers()           # flush traces before the process exits


if __name__ == "__main__":
    sys.exit(cli())
