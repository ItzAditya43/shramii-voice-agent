"""The LangGraph: three agents wired with typed state, conditional routing and a human interrupt.

    START -> next_visit --(queue empty)--> build_schedule -> END
                 |
                 v
              precheck --(do-not-call)--> decision_agent
                 |
                 v
          calling_agent <--(no answer: redial / wrong key: replay menu)
                 |
     (1 or 3)    v           (2, no answer x2, wrong key x2, opt-out)
          detail_agent ----------------------------------> decision_agent
             |     ^                                            |
    question v     | vague time                    needs human? |---> human_handoff (interrupt)
         faq_agent  clarify                                     |             |
             |_____________> decision_agent                     v             v
                                                         record_outcome <-----
                                                                |
                                                                v
                                                           next_visit (loop)
"""
from __future__ import annotations

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from .agents.calling import calling_agent, precheck, route_after_call
from .agents.decision import build_schedule, decision_agent, human_handoff, route_after_decision
from .agents.detail import clarify, detail_agent, faq_agent, route_after_detail
from .context import AgentContext
from .llm import provider_label
from .state import DayState


def next_visit(state: DayState, runtime: Runtime[AgentContext]) -> dict:
    """Take the next visit off the queue and load it from PostgreSQL."""
    queue = list(state.get("queue", []))
    if not queue:
        return {"current": None}
    ctx = runtime.context
    v = ctx.sql.visit(queue.pop(0))
    current = {
        "visit_id": v["id"], "customer_id": v["customer_id"], "customer_name": v["customer_name"],
        "language": v["language"], "appliance": v["appliance"], "booked_slot": v["booked_slot_id"],
        "booked_technician": v["booked_technician_id"], "dial_attempts": 0, "key_attempts": 0,
        "max_dials": ctx.max_dials, "max_menu_tries": ctx.max_menu_tries, "seq": 0, "last_input": None,
        "call_outcome": None, "transcript": [], "asked": [], "replies": [], "details": None,
        "clarify_count": 0, "faq": None, "decision": None, "handoff": None,
    }
    return {"queue": queue, "current": current}


def route_next(state: DayState) -> str:
    if state.get("current") is None:
        return "build_schedule" if state.get("build_schedule", True) else END
    return "precheck"


def route_precheck(state: DayState) -> str:
    return "decision_agent" if state["current"].get("call_outcome") == "skipped_opt_out" else "calling_agent"


STATUS = {"release": "released_rebook", "move": "reschedule_requested", "keep": "confirmed", "hold": "unconfirmed"}


def record_outcome(state: DayState, runtime: Runtime[AgentContext]) -> dict:
    """Persist the finished call: visit status -> PostgreSQL, transcript + JSON + decision -> MongoDB."""
    cur, ctx = state["current"], runtime.context
    dec = cur["decision"]
    status = "cancelled" if cur["call_outcome"] == "cancelled" else STATUS[dec["action"]]
    if dec["needs_human"] and dec["action"] == "hold":
        status = "needs_human"
    ctx.sql.set_visit_status(cur["visit_id"], status)
    doc = {
        "run_id": state["run_id"], "visit_date": state["visit_date"], "visit_id": cur["visit_id"],
        "customer_id": cur["customer_id"], "customer_name": cur["customer_name"], "language": cur["language"],
        "appliance": cur["appliance"], "booked_slot": cur["booked_slot"], "call_outcome": cur["call_outcome"],
        "dial_attempts": cur["dial_attempts"], "transcript": cur["transcript"], "extracted": cur["details"],
        "faq": cur["faq"], "decision": dec, "visit_status": status, "llm": provider_label(),
        "handoff": cur["handoff"] or {"required": False},
    }
    ctx.mongo.save_call_session(doc)
    outcome = {k: doc[k] for k in ("visit_id", "customer_name", "call_outcome", "extracted", "faq", "decision",
                                   "handoff", "visit_status", "transcript", "dial_attempts")}
    return {"outcomes": [outcome], "current": None}


def build_graph(checkpointer=None):
    g = StateGraph(DayState, context_schema=AgentContext)
    g.add_node("next_visit", next_visit)
    g.add_node("precheck", precheck)
    g.add_node("calling_agent", calling_agent)
    g.add_node("detail_agent", detail_agent)
    g.add_node("faq_agent", faq_agent)
    g.add_node("clarify", clarify)
    g.add_node("decision_agent", decision_agent)
    g.add_node("human_handoff", human_handoff)
    g.add_node("record_outcome", record_outcome)
    g.add_node("build_schedule", build_schedule)

    g.add_edge(START, "next_visit")
    g.add_conditional_edges("next_visit", route_next, ["precheck", "build_schedule", END])
    g.add_conditional_edges("precheck", route_precheck, ["calling_agent", "decision_agent"])
    g.add_conditional_edges("calling_agent", route_after_call, ["calling_agent", "detail_agent", "decision_agent"])
    g.add_conditional_edges("detail_agent", route_after_detail, ["faq_agent", "clarify", "decision_agent"])
    g.add_conditional_edges("faq_agent", route_after_detail, ["clarify", "decision_agent"])
    g.add_conditional_edges("clarify", route_after_detail, ["faq_agent", "decision_agent"])
    g.add_conditional_edges("decision_agent", route_after_decision, ["human_handoff", "record_outcome"])
    g.add_edge("human_handoff", "record_outcome")
    g.add_edge("record_outcome", "next_visit")
    g.add_edge("build_schedule", END)
    return g.compile(checkpointer=checkpointer or InMemorySaver())
