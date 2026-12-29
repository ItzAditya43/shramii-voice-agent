"""Agent 1 - Calling agent: dial, play the 1/2/3 menu, reply to the choice, save every response."""
from __future__ import annotations

from langchain_core.prompts import ChatPromptTemplate
from langgraph.runtime import Runtime

from ..context import AgentContext
from ..llm import structured_step
from ..messages import APPLIANCE_NAME, say, slot_label
from ..schemas import MenuIntent
from ..state import DayState
from . import rules

KEYS = {"1": "confirmed", "2": "cancelled", "3": "reschedule"}

MENU_PROMPT = ChatPromptTemplate.from_messages([
    ("system",
     "You classify what a customer said on an automated call that asked: 'Press 1 to confirm tomorrow's "
     "appliance repair visit, 2 to cancel, 3 to reschedule.' The customer spoke instead of pressing a key. "
     "The reply may be English, Hindi or Hinglish. Pick: confirm, cancel, reschedule, opt_out (asks not to be "
     "called / to stop calls), or unclear. Asking not to be called is opt_out even if rude or short."),
    ("human", "{speech}"),
])


def menu_intent_step():
    return structured_step("menu_intent", MenuIntent, MENU_PROMPT, rules.parse_menu_speech)


def _turn(speaker: str, text: str) -> dict:
    return {"speaker": speaker, "text": text}


def precheck(state: DayState, runtime: Runtime[AgentContext]) -> dict:
    """Never call a customer who opted out (do_not_call flag in PostgreSQL)."""
    cur, ctx = state["current"], runtime.context
    if not ctx.sql.is_do_not_call(cur["customer_id"]):
        return {}
    ctx.sql.record_call_response(state["run_id"], cur["visit_id"], cur["customer_id"], 0, "skipped", None,
                                 "skipped_opt_out")
    note = "Customer is on the do-not-call list (opted out earlier). Call NOT placed."
    return {"current": {**cur, "call_outcome": "skipped_opt_out", "transcript": cur["transcript"] + [_turn("system", note)]}}


def calling_agent(state: DayState, runtime: Runtime[AgentContext]) -> dict:
    """One dial attempt, or one replay of the menu after a wrong key / unclear reply."""
    cur, ctx = dict(state["current"]), runtime.context
    lang, tr = cur["language"], list(cur["transcript"])
    in_call = cur["key_attempts"] > 0            # already answered, we are replaying the menu

    if in_call:
        prompt = say("menu", lang)
    else:
        cur["dial_attempts"] += 1
        retry = " (retry, would be ~30 min later in production)" if cur["dial_attempts"] > 1 else ""
        tr.append(_turn("system", f"Dialling customer, attempt {cur['dial_attempts']}{retry}."))
        prompt = say("greeting", lang, name=cur["customer_name"], appliance=APPLIANCE_NAME[cur["appliance"]],
                     slot=slot_label(cur["booked_slot"])) + " " + say("menu", lang)

    reply = ctx.channel.menu(cur["visit_id"], prompt)
    agent_reply: list[str] = []
    if reply is None and not in_call:
        outcome, input_type = "no_answer", "none"
        tr.append(_turn("system", "No answer."))
    else:
        tr.append(_turn("agent", prompt))
        tr.append(_turn("customer", reply if reply is not None else "(silence)"))
        cur["key_attempts"] += 1
        text = (reply or "").strip()
        if text.isdigit():
            input_type = "dtmf"
            outcome = KEYS.get(text, "wrong_key")
        elif not text:
            input_type, outcome = "none", "unclear"
        else:
            input_type = "speech"
            intent = menu_intent_step().invoke({"speech": text}).intent
            outcome = {"confirm": "confirmed", "cancel": "cancelled"}.get(intent, intent)

        if outcome == "wrong_key":
            agent_reply.append(say("wrong_key", lang, key=text))
        elif outcome == "unclear":
            agent_reply.append(say("unclear", lang))
        else:
            agent_reply.append(say(outcome, lang))
        if outcome in ("wrong_key", "unclear") and cur["key_attempts"] >= cur["max_menu_tries"]:
            agent_reply.append(say("give_up_keys", lang))

    for line in agent_reply:
        ctx.channel.say(cur["visit_id"], line)
        tr.append(_turn("agent", line))
    if outcome == "opt_out":
        ctx.sql.set_opt_out(cur["customer_id"])              # saved immediately: never call again
        tr.append(_turn("system", "Opt-out saved: customers.do_not_call = true."))

    cur["seq"] += 1
    ctx.sql.record_call_response(state["run_id"], cur["visit_id"], cur["customer_id"], cur["seq"], input_type,
                                 reply, outcome)
    cur.update(call_outcome=outcome, last_input=reply, transcript=tr)
    return {"current": cur}


def route_after_call(state: DayState) -> str:
    """Conditional edge: retry, replay the menu, collect details, or go straight to the decision agent."""
    cur = state["current"]
    o = cur["call_outcome"]
    if o == "no_answer" and cur["dial_attempts"] < cur["max_dials"]:
        return "calling_agent"
    if o in ("wrong_key", "unclear") and cur["key_attempts"] < cur["max_menu_tries"]:
        return "calling_agent"
    if o in ("confirmed", "reschedule"):
        return "detail_agent"
    return "decision_agent"
