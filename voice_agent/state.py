"""Typed LangGraph state.

One graph run covers a calling session: it takes visits off `queue` one at a time, runs the
calling -> detail -> decision agents on the `current` visit, appends the result to `outcomes`,
and when the queue is empty the decision agent builds tomorrow's schedule.
"""
from __future__ import annotations

import operator
from typing import Annotated, Literal, Optional, TypedDict

CallOutcome = Literal["confirmed", "cancelled", "reschedule", "no_answer", "wrong_key", "unclear", "opt_out",
                      "skipped_opt_out"]


class Turn(TypedDict):
    speaker: Literal["agent", "customer", "system"]
    text: str


class VisitDecision(TypedDict, total=False):
    action: Literal["keep", "move", "release", "hold"]   # what to do with the booked slot
    target_window: Optional[str]                          # for "move": S1..S4/morning/afternoon/evening/any
    tentative: bool                                       # slot kept but not confirmed
    needs_human: bool
    priority: Literal["normal", "urgent"]
    follow_up: Optional[str]                              # e.g. "rebook another day", "SMS only"
    reason: str                                           # one line, shown everywhere


class VisitWork(TypedDict, total=False):
    """Working state for the visit currently being called."""
    visit_id: str
    customer_id: str
    customer_name: str
    language: str
    appliance: str
    booked_slot: str
    booked_technician: str
    dial_attempts: int             # times we dialled (retry on no answer)
    key_attempts: int              # menu replies received in an answered call
    max_dials: int
    max_menu_tries: int
    seq: int                       # call_responses rows written for this visit (attempt number)
    last_input: Optional[str]
    call_outcome: Optional[CallOutcome]
    transcript: list[Turn]
    asked: list[str]               # questions the detail agent asked
    replies: list[str]             # customer's free-text answers, same order as `asked`
    details: Optional[dict]        # VisitDetails as dict
    clarify_count: int
    faq: Optional[dict]            # FaqAnswer as dict
    decision: Optional[VisitDecision]
    handoff: Optional[dict]        # filled when a human was asked


class DayState(TypedDict, total=False):
    run_id: str
    visit_date: str                                   # ISO date of "tomorrow"
    queue: list[str]                                  # visit ids still to call
    current: Optional[VisitWork]
    outcomes: Annotated[list[dict], operator.add]     # one entry per finished call (reducer appends)
    build_schedule: bool                              # False = only call, do not rebuild the schedule
    schedule: list[dict]                              # final technician schedule
    decisions: list[dict]                             # decision agent log (one line reason each)
