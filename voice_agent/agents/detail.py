"""Agent 2 - Detail agent: ask problem, landmark and preferred slot; turn free text into VisitDetails JSON.

Also hosts the RAG step (faq_agent) for questions the customer asks, and one clarifying question
when the preferred time is vague.
"""
from __future__ import annotations

from langchain_core.prompts import ChatPromptTemplate
from langgraph.runtime import Runtime

from ..context import AgentContext
from ..llm import structured_step
from ..messages import APPLIANCE_NAME, say
from ..mock_data import WINDOWS
from ..rag.qa import answer_question
from ..schemas import VisitDetails
from ..state import DayState
from . import rules

QUESTIONS = ["q_problem", "q_landmark", "q_slot"]
SAFETY_QUESTION = "What should I do if I smell burning or see smoke or sparks from the appliance?"

EXTRACT_PROMPT = ChatPromptTemplate.from_messages([
    ("system",
     "You extract structured data from a phone conversation with a customer of a home appliance repair "
     "service in Bengaluru. Replies can be English, Hindi (Devanagari) or Hinglish. Return JSON only through "
     "the schema.\n"
     "Slots: S1 = 9-11 AM, S2 = 11 AM-1 PM, S3 = 2-4 PM, S4 = 4-6 PM. If only a part of day is given use "
     "morning / afternoon / evening ('after lunch' and 'dopahar' = afternoon, 'subah' = morning, 'shaam' = "
     "evening). Clock times map to the slot that contains them ('9 baje' = S1, '3 PM' = S3). No time given = "
     "unclear.\n"
     "slot_certainty: firm if clear; tentative if hedged ('maybe', 'shayad', 'not sure', 'dekhte hain'); none "
     "if no time.\n"
     "language: hi only for Devanagari script; Hindi written in Latin letters ('theek se', 'aa jao') is hinglish.\n"
     "problem: short English summary (translate Hindi). landmark: keep the customer's own words.\n"
     "available_tomorrow=false if they say they will not be home or cannot do tomorrow.\n"
     "urgent=true only for safety risks: burning smell, smoke, sparks, shock, gas leak, fire.\n"
     "customer_question: copy any question the customer asked, verbatim; else null.\n"
     "opt_out=true if they ask not to be called again.\n"
     "Use null for anything the customer did not say. Do not invent details."),
    ("human", "Appliance on the booking: {appliance}\nConversation so far:\n{conversation}"),
])


def extract_step():
    return structured_step("extract_details", VisitDetails, EXTRACT_PROMPT, rules.extract_details)


def extract(cur: dict, questions: list[str], replies: list[str]) -> dict:
    conversation = "\n".join(f"Agent: {q}\nCustomer: {r or '(no reply)'}" for q, r in zip(questions, replies))
    details: VisitDetails = extract_step().invoke({
        "conversation": conversation, "appliance": cur["appliance"],
        "replies_list": replies, "language": cur["language"]})
    return details.model_dump()


def _turn(speaker: str, text: str) -> dict:
    return {"speaker": speaker, "text": text}


def detail_agent(state: DayState, runtime: Runtime[AgentContext]) -> dict:
    cur, ctx = dict(state["current"]), runtime.context
    lang, tr = cur["language"], list(cur["transcript"])
    asked, replies = [], []
    details: dict = {}
    for i, key in enumerate(QUESTIONS):
        q = say(key, lang, appliance=APPLIANCE_NAME[cur["appliance"]])
        r = ctx.channel.ask(cur["visit_id"], q)
        tr += [_turn("agent", q), _turn("customer", r if r is not None else "(silence)")]
        asked.append(q)
        replies.append(r or "")
        if i == 0:
            # Check the first answer straight away: no point asking for a landmark if they won't be home,
            # and a safety problem must be handled first.
            details = extract(cur, asked, replies)
            if not details["available_tomorrow"] or details["urgent"] or details["opt_out"]:
                break
    if len(replies) > 1:
        details = extract(cur, asked, replies)

    if details["opt_out"]:
        ctx.sql.set_opt_out(cur["customer_id"])
        line = say("opt_out", lang)
        tr += [_turn("agent", line), _turn("system", "Opt-out saved: customers.do_not_call = true.")]
    elif not details["available_tomorrow"]:
        line = say("not_home", lang)
        tr.append(_turn("agent", line))
    elif details["urgent"]:
        advice = answer_question(SAFETY_QUESTION)                # safety advice comes from the FAQ (RAG)
        line = say("urgent", lang, advice=advice["answer"] if advice["found"] else "Please switch it off and unplug it.")
        tr.append(_turn("agent", line))
    else:
        line = None
    if line:
        ctx.channel.say(cur["visit_id"], line)
    cur.update(details=details, transcript=tr, replies=replies, asked=asked)
    return {"current": cur}


def faq_agent(state: DayState, runtime: Runtime[AgentContext]) -> dict:
    """RAG: answer the customer's question from the FAQ / price list, or say it is not known."""
    cur, ctx = dict(state["current"]), runtime.context
    question = cur["details"]["customer_question"]
    result = answer_question(question)
    ctx.channel.say(cur["visit_id"], result["answer"])
    note = (f"RAG: retrieved {result['retrieved']}, found={result['found']}"
            + ("" if result["found"] else " -> will hand to a human"))
    cur.update(faq={"question": question, **result},
               transcript=cur["transcript"] + [_turn("agent", result["answer"]), _turn("system", note)])
    return {"current": cur}


def clarify(state: DayState, runtime: Runtime[AgentContext]) -> dict:
    """Ask once more when the time preference is vague, then re-extract."""
    cur, ctx = dict(state["current"]), runtime.context
    window = cur["details"]["preferred_slot"]
    key = {"afternoon": "q_clarify_afternoon", "morning": "q_clarify_morning"}.get(window, "q_clarify_any")
    q = say(key, cur["language"])
    r = ctx.channel.ask(cur["visit_id"], q)
    asked, replies = cur["asked"] + [q], cur["replies"] + [r or ""]
    details = extract(cur, asked, replies)
    # A reply that adds nothing ("not sure") must not erase the window we already have.
    if details["preferred_slot"] == "unclear" and window != "unclear":
        details["preferred_slot"] = window
        details["slot_certainty"] = "tentative"
    cur.update(details=details, asked=asked, replies=replies, clarify_count=cur["clarify_count"] + 1,
               transcript=cur["transcript"] + [_turn("agent", q), _turn("customer", r if r is not None else "(silence)")])
    return {"current": cur}


def needs_clarification(cur: dict) -> bool:
    d = cur["details"]
    if not d["available_tomorrow"] or d["urgent"] or d["opt_out"]:
        return False
    window = d["preferred_slot"]
    if d["slot_certainty"] == "tentative":
        return True
    if cur["call_outcome"] == "reschedule" and window == "unclear":
        return True
    # a part-of-day window that doesn't contain the booked slot: ask which slot
    return window in ("morning", "afternoon") and cur["booked_slot"] not in WINDOWS[window]


def route_after_detail(state: DayState) -> str:
    cur = state["current"]
    d = cur["details"]
    if d.get("customer_question") and cur.get("faq") is None and d["available_tomorrow"] and not d["opt_out"]:
        return "faq_agent"
    if cur["clarify_count"] < 1 and needs_clarification(cur):
        return "clarify"
    return "decision_agent"
