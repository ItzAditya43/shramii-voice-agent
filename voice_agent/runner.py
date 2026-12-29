"""Run the graph for a list of visits, resuming every human-handoff interrupt."""
from __future__ import annotations

from datetime import datetime
from typing import Callable

from langgraph.types import Command
from langchain_core.runnables import RunnableLambda

from .context import AgentContext
from .graph import build_graph
from .llm import provider_label


def simulated_human(request: dict) -> dict:
    """Stand-in for the human team in batch runs: acknowledges and queues the case (deterministic)."""
    if request["priority"] == "urgent":
        action = "priority dispatch: first job of the day, team lead calls customer within 15 minutes"
    else:
        action = f"queued for human follow-up ({request.get('follow_up') or 'callback'})"
    return {"by": "simulated-human-queue", "action": action}


def console_human(request: dict) -> dict:
    print("\n  >>> HUMAN HANDOFF (graph paused by interrupt)")
    for k, v in request.items():
        print(f"      {k}: {v}")
    note = input("  HUMAN AGENT, type your decision (Enter = queue for callback): ").strip()
    return {"by": "operator", "action": note or "queued for callback"}


def run_day(ctx: AgentContext, visit_ids: list[str], *, run_id: str | None = None, build_schedule: bool = True,
            human: Callable[[dict], dict] = simulated_human, label: str = "day-run") -> dict:
    run_id = run_id or f"run-{datetime.now():%Y%m%d-%H%M%S}"

    meta = {"run_id": run_id, "llm": provider_label(), "visits": visit_ids}

    def _run(_: object) -> dict:
        graph = build_graph()
        config = {"configurable": {"thread_id": run_id}, "recursion_limit": 400}
        state = {"run_id": run_id, "visit_date": ctx.visit_date.isoformat(), "queue": list(visit_ids),
                 "outcomes": [], "build_schedule": build_schedule, "schedule": [], "decisions": []}
        result = graph.invoke(state, config, context=ctx)
        handoffs = []
        while result.get("__interrupt__"):
            request = result["__interrupt__"][0].value
            response = human(request)
            handoffs.append({"request": request, "response": response})
            result = graph.invoke(Command(resume=response), config, context=ctx)
        result["handoff_log"] = handoffs
        result["run_id"] = run_id
        return result

    # One LangSmith trace per run: the graph invokes and every resume nest under this parent run
    # (a RunnableLambda parent passes its callbacks down through LangChain's run context).
    return RunnableLambda(_run).invoke(None, {"run_name": label, "tags": [label, provider_label()], "metadata": meta})
