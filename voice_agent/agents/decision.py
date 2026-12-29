"""Agent 3 - Decision agent.

decision_agent  (per call)  decides what happens to this visit's slot, tells the customer, and flags
                            unclear / urgent cases for a human. One-line reason for every decision.
build_schedule  (end of run) builds tomorrow's technician schedule: keeps, moves, releases, then fills
                            freed slots from the waiting list (first come, first served, skill match).

Both are deterministic rules on top of the LLM-extracted JSON: language understanding is the LLM's
job, booking is not.
"""
from __future__ import annotations

from datetime import datetime, timezone

from langgraph.runtime import Runtime
from langgraph.types import interrupt

from ..context import AgentContext
from ..db import DoubleBookingError
from ..messages import APPLIANCE_NAME, say, slot_label
from ..mock_data import SLOT_LABEL, WINDOWS
from ..scheduling import Grid, label, window_available
from ..state import DayState, VisitDecision


def _turn(speaker: str, text: str) -> dict:
    return {"speaker": speaker, "text": text}


# ----------------------------------------------------------------------------- per call
def decide(cur: dict, techs: list[dict], visits: list[dict]) -> tuple[VisitDecision, str | None]:
    """Return (decision, line to say to the customer or None)."""
    o, d, lang = cur["call_outcome"], cur.get("details") or {}, cur["language"]
    booked = cur["booked_slot"]
    hold = lambda reason, follow=None: VisitDecision(action="hold", tentative=True, needs_human=True,
                                                     priority="normal", follow_up=follow, reason=reason)
    if o == "skipped_opt_out":   # a later calling round: skip quietly, the first opt-out already went to a human
        return VisitDecision(action="hold", tentative=True, needs_human=False, priority="normal",
                             follow_up="SMS/WhatsApp only, never call",
                             reason="On the do-not-call list, so no call was placed; slot stays held, "
                                    "confirmation goes by SMS only."), None
    if o == "no_answer":
        return hold(f"No answer after {cur['dial_attempts']} attempts; slot {booked} held as unconfirmed, human to "
                    "follow up by SMS before the evening cut-off.", "SMS + one manual call"), None
    if o in ("wrong_key", "unclear"):
        what = f"pressed invalid key '{cur['last_input']}'" if o == "wrong_key" else "gave unclear replies"
        return hold(f"Customer {what} {cur['key_attempts']} times; intent unknown, slot held, human to call back.",
                    "manual call"), None
    if o == "opt_out" or d.get("opt_out"):
        return hold("Asked not to be called again: opt-out saved; visit not cancelled, slot held, human to confirm "
                    "by SMS only.", "SMS/WhatsApp only, never call"), None
    if o == "cancelled":
        return VisitDecision(action="release", tentative=False, needs_human=False, priority="normal",
                             reason="Customer pressed 2 to cancel; slot freed for the waiting list."), None
    if not d.get("available_tomorrow", True):
        return VisitDecision(action="release", tentative=False, needs_human=False, priority="normal",
                             follow_up="rebook another day",
                             reason="Confirmed, then said they will not be home; slot released to avoid a wasted "
                                    "trip, customer to be rebooked for another day."), None
    if d.get("urgent"):
        return VisitDecision(action="keep", tentative=False, needs_human=True, priority="urgent",
                             follow_up="priority dispatch",
                             reason=f"Safety risk reported ({d.get('urgent_reason') or 'urgent'}); safety advice "
                                    "given from FAQ, escalated to human for priority dispatch, slot kept."), None

    faq = cur.get("faq")
    unanswered = bool(faq and not faq["found"])
    q_note = f" Question \"{faq['question']}\" is not in the FAQ/price list: passed to a human." if unanswered else ""
    window, certainty = d.get("preferred_slot", "unclear"), d.get("slot_certainty", "none")
    wants_change = o == "reschedule" or (window not in ("unclear", "any") and booked not in WINDOWS.get(window, []))

    if not wants_change:
        dec = VisitDecision(action="keep", tentative=False, needs_human=unanswered, priority="normal",
                            reason=f"Confirmed; problem, landmark and time collected; booked slot {booked} kept."
                                   + q_note)
        return dec, say("slot_same", lang, current=slot_label(booked))
    if window == "unclear":                      # reschedule asked, but no usable time given
        return hold("Wants to reschedule but gave no usable time; slot held, human to agree a time." + q_note,
                    "manual call"), None
    if window == "any":                          # "any time is fine": nothing to move
        return (VisitDecision(action="keep", tentative=False, needs_human=unanswered, priority="normal",
                              reason=f"Any time suits the customer; booked slot {booked} kept." + q_note),
                say("slot_same", lang, current=slot_label(booked)))

    visit = next(v for v in visits if v["id"] == cur["visit_id"])
    free, slot = window_available(techs, visits, visit, window)
    wanted = slot_label(window)
    if certainty == "tentative":
        if free:
            return (VisitDecision(action="move", target_window=window, tentative=True, needs_human=True,
                                  priority="normal",
                                  reason=f"Vague time (\"{cur['replies'][2] if len(cur['replies']) > 2 else window}\"),"
                                         f" still unsure after one clarifying question; tentatively moved to "
                                         f"{wanted}, human to confirm the exact slot." + q_note),
                    say("slot_tentative", lang, wanted=slot_label(slot)))
        return hold(f"Vague time and {wanted} has no free {APPLIANCE_NAME[cur['appliance']]} technician; slot "
                    f"{booked} held, human to agree a time." + q_note, "manual call"), \
            say("slot_full", lang, wanted=wanted, current=slot_label(booked))
    if free:
        return (VisitDecision(action="move", target_window=window, tentative=False, needs_human=unanswered,
                              priority="normal",
                              reason=f"Asked for {wanted}; a matching technician is free there, so the visit moves "
                                     f"from {booked}." + q_note),
                say("slot_ok", lang, wanted=slot_label(slot)))
    cap = Grid(techs).capacity(cur["appliance"], window) if window in SLOT_LABEL else None
    app = APPLIANCE_NAME[cur["appliance"]]
    full = ("it is full" if not cap else f"the only {app} technician on that slot is booked" if cap == 1
            else f"{'both' if cap == 2 else f'all {cap}'} {app} technicians on that slot are booked")
    return (VisitDecision(action="keep", tentative=False, needs_human=unanswered, priority="normal",
                          follow_up=f"move to {window} if it frees up",
                          reason=f"Asked for {wanted} but {full}; kept the booked {booked} slot and noted the "
                                 "preference." + q_note),
            say("slot_full", lang, wanted=wanted, current=slot_label(booked)))


def decision_agent(state: DayState, runtime: Runtime[AgentContext]) -> dict:
    cur, ctx = dict(state["current"]), runtime.context
    decision, line = decide(cur, ctx.sql.technicians(), ctx.sql.visits(ctx.visit_date))
    tr = list(cur["transcript"])
    if line:
        ctx.channel.say(cur["visit_id"], line)
        tr.append(_turn("agent", line))
    if cur["call_outcome"] in ("confirmed", "reschedule") and not (cur.get("details") or {}).get("opt_out"):
        closing = say("closing", cur["language"])
        ctx.channel.say(cur["visit_id"], closing)
        tr.append(_turn("agent", closing))
    tr.append(_turn("system", f"Decision: {decision['action']} - {decision['reason']}"))
    cur.update(decision=decision, transcript=tr)
    return {"current": cur}


def route_after_decision(state: DayState) -> str:
    return "human_handoff" if state["current"]["decision"]["needs_human"] else "record_outcome"


def human_handoff(state: DayState, runtime: Runtime[AgentContext]) -> dict:
    """Pause the graph (LangGraph interrupt) until a human acknowledges / decides. Resume value is stored."""
    cur = dict(state["current"])
    dec = cur["decision"]
    request = {"visit_id": cur["visit_id"], "customer": cur["customer_name"], "call_outcome": cur["call_outcome"],
               "priority": dec["priority"], "reason": dec["reason"], "follow_up": dec.get("follow_up"),
               "last_customer_words": next((t["text"] for t in reversed(cur["transcript"])
                                            if t["speaker"] == "customer"), None)}
    human = interrupt(request)                     # graph stops here; runner resumes with Command(resume=...)
    cur["handoff"] = {"required": True, "reason": dec["reason"], "priority": dec["priority"],
                      "follow_up": dec.get("follow_up"), "requested_at": datetime.now(timezone.utc).isoformat(),
                      "human_response": human}
    cur["transcript"] = cur["transcript"] + [_turn("system", f"Handed to human ({dec['priority']}): {human}")]
    return {"current": cur}


# ----------------------------------------------------------------------------- end of run
def allocate(techs: list[dict], visits: list[dict], decisions: dict[str, dict], waitlist: list[dict]):
    """Pure function: build the schedule. Returns (rows, log). Tested without any database."""
    g = Grid(techs)
    names = g.names
    rows, log = [], []
    vmap = {v["id"]: v for v in visits}

    def add_row(slot, tech, *, visit_id=None, waitlist_id=None, status, needs_human, reason):
        g.place(slot, tech, visit_id or waitlist_id)
        rows.append(dict(technician_id=tech, slot_id=slot, visit_id=visit_id, waitlist_id=waitlist_id,
                         status=status, needs_human=needs_human, reason=reason))

    def logline(subject, kind, action, reason, slot=None, tech=None, needs_human=False):
        log.append(dict(subject_id=subject, subject_type=kind, action=action, slot=slot,
                        technician=names.get(tech) if tech else None, needs_human=needs_human, reason=reason))

    # 1. Every visit holds its booked cell first (so nobody is pushed out by a move).
    for v in visits:
        g.cells[(v["booked_slot_id"], v["booked_technician_id"])] = v["id"]

    # 2. Releases free their cells.
    for v in visits:
        dec = decisions.get(v["id"])
        if dec and dec["action"] == "release":
            g.release(v["booked_slot_id"], v["booked_technician_id"], by=v["id"])
            logline(v["id"], "visit", "release", dec["reason"], v["booked_slot_id"], v["booked_technician_id"])

    def status_of(dec):
        if dec.get("priority") == "urgent":
            return "urgent"
        return "tentative" if dec.get("tentative") else "confirmed"

    # 3. Moves, in call order: take the earliest free matching cell in the wanted window.
    for v in visits:
        dec = decisions.get(v["id"])
        if not dec or dec["action"] != "move":
            continue
        g.cells[(v["booked_slot_id"], v["booked_technician_id"])] = None      # let it compete for its own cell
        cell = g.find(v["appliance"], dec["target_window"], v["booked_technician_id"])
        if cell is None:                                                     # someone took it: stay put
            cell = (v["booked_slot_id"], v["booked_technician_id"])
            reason = dec["reason"] + " (At scheduling time the window was full: kept the booked slot.)"
        else:
            reason = dec["reason"] + f" Assigned {label(cell[0], names[cell[1]])}."
            if cell != (v["booked_slot_id"], v["booked_technician_id"]):
                g.freed_by[(v["booked_slot_id"], v["booked_technician_id"])] = v["id"]
        add_row(*cell, visit_id=v["id"], status=status_of(dec), needs_human=dec["needs_human"], reason=reason)
        logline(v["id"], "visit", "move", reason, *cell, needs_human=dec["needs_human"])

    # 4. Keeps and holds stay in their booked cell (not called in this run = kept as booked).
    for v in visits:
        dec = decisions.get(v["id"])
        if dec and dec["action"] in ("release", "move"):
            continue
        cell = (v["booked_slot_id"], v["booked_technician_id"])
        g.cells[cell] = None
        if dec is None:
            dec = dict(action="keep", tentative=False, needs_human=False, priority="normal",
                       reason="Not called in this run; kept as booked.")
        status = "booked" if v["id"] not in decisions else status_of(dec)
        add_row(*cell, visit_id=v["id"], status=status, needs_human=dec["needs_human"], reason=dec["reason"])
        logline(v["id"], "visit", dec["action"], dec["reason"], *cell, needs_human=dec["needs_human"])

    # 5. Fill whatever is still free from the waiting list (first come, first served, skill + window match).
    for w in waitlist:
        cell = g.find(w["appliance"], w["preferred_window"])
        app = APPLIANCE_NAME.get(w["appliance"], w["appliance"])
        if cell is None:
            free = [k for k, job in g.cells.items() if job is None]
            why = ("no free slots left" if not free else
                   f"free slot(s) {', '.join(f'{s}/{names[t]}' for s, t in sorted(free))} have no {app} technician "
                   f"in the '{w['preferred_window']}' window")
            logline(w["id"], "waitlist", "stay_waiting", f"{w['customer_name']} ({app}) stays on the waiting list: {why}.")
            continue
        src = g.freed_by.get(cell)
        reason = (f"Filled {label(cell[0], names[cell[1]])}" + (f" (freed by {src})" if src else "")
                  + f" with waiting-list {w['id']} {w['customer_name']}: {app}, prefers '{w['preferred_window']}', "
                    "earliest in line with a matching technician; to be confirmed by call.")
        add_row(*cell, waitlist_id=w["id"], status="waitlist_offer", needs_human=False, reason=reason)
        logline(w["id"], "waitlist", "fill", reason, *cell)

    free = sorted(k for k, job in g.cells.items() if job is None)
    for s, t in free:
        logline(f"{s}-{t}", "slot", "empty", f"{s} {SLOT_LABEL[s]} with {names[t]} left empty: no waiting-list match.")
    rows.sort(key=lambda r: (r["technician_id"], r["slot_id"]))
    return rows, log


def build_schedule(state: DayState, runtime: Runtime[AgentContext]) -> dict:
    ctx = runtime.context
    decisions = {o["visit_id"]: o["decision"] for o in state.get("outcomes", []) if o.get("decision")}
    rows, log = allocate(ctx.sql.technicians(), ctx.sql.visits(ctx.visit_date), decisions,
                         ctx.sql.waiting_list(ctx.visit_date))
    ctx.sql.clear_schedule(ctx.visit_date)
    for r in rows:
        try:
            ctx.sql.book(ctx.visit_date, r["technician_id"], r["slot_id"], visit_id=r["visit_id"],
                         waitlist_id=r["waitlist_id"], status=r["status"], needs_human=r["needs_human"],
                         reason=r["reason"], run_id=state["run_id"])
        except DoubleBookingError as e:       # defence in depth: the allocator should never get here
            log.append(dict(subject_id=r["visit_id"] or r["waitlist_id"], subject_type="error",
                            action="rejected_double_booking", reason=str(e), needs_human=True))
    ctx.mongo.log_decisions(state["run_id"], log)
    return {"schedule": rows, "decisions": log}
