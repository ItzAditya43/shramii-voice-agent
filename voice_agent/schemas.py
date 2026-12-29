"""Pydantic schemas used for LangChain structured output (and by the rule-based fallback)."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

Appliance = Literal["AC", "refrigerator", "washing_machine", "microwave", "other"]
SlotPref = Literal["S1", "S2", "S3", "S4", "morning", "afternoon", "evening", "any", "unclear"]


class MenuIntent(BaseModel):
    """What a customer meant when they spoke instead of pressing a key at the IVR menu."""
    intent: Literal["confirm", "cancel", "reschedule", "opt_out", "unclear"] = Field(
        description="confirm = keep tomorrow's visit, cancel = cancel it, reschedule = change time, "
                    "opt_out = asks not to be called again, unclear = anything else")
    reason: str = Field(description="One short sentence explaining the choice")


class VisitDetails(BaseModel):
    """Structured details collected by the detail agent from free-text Hindi/English/Hinglish replies."""
    language: Literal["en", "hi", "hinglish"] = Field(
        description="Language of the customer's replies: en, hi (Devanagari Hindi) or hinglish (Hindi in Latin script)")
    appliance: Optional[Appliance] = Field(default=None, description="Appliance mentioned, if any")
    problem: Optional[str] = Field(default=None, description="The appliance problem, short, in English")
    landmark: Optional[str] = Field(default=None, description="Address landmark, as said by the customer (keep the original words)")
    preferred_slot: SlotPref = Field(
        default="unclear",
        description="S1=9-11 AM, S2=11 AM-1 PM, S3=2-4 PM, S4=4-6 PM; morning/afternoon/evening if only a part of "
                    "day is given ('after lunch' = afternoon); any = no preference; unclear = not stated")
    slot_certainty: Literal["firm", "tentative", "none"] = Field(
        default="none", description="firm = clear time; tentative = hedged ('maybe', 'shayad', 'not sure'); none = no time given")
    available_tomorrow: bool = Field(default=True, description="False if the customer says they will not be home / not available tomorrow")
    urgent: bool = Field(default=False, description="True for safety risks: burning smell, smoke, sparks, electric shock, gas leak")
    urgent_reason: Optional[str] = Field(default=None, description="Why it is urgent, if urgent")
    customer_question: Optional[str] = Field(default=None, description="A question the customer asked (e.g. about cost), verbatim")
    opt_out: bool = Field(default=False, description="True if the customer asks not to be called again")


class FaqAnswer(BaseModel):
    """Answer grounded in the FAQ / price list, or an explicit 'not found'."""
    found: bool = Field(description="True only if the context directly answers the question")
    answer: str = Field(description="Short answer for the customer. If not found, say you do not have that information")
    source_ids: list[str] = Field(default_factory=list, description="IDs of the FAQ / price entries used")
