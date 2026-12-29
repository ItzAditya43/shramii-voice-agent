"""Deterministic, keyword-based parsers.

Used (a) in offline mode so the 8 test cases are reproducible, and (b) as the fallback when the
LLM is rate-limited or down. They return the same Pydantic objects as the LLM path.
Covers English, Hindi (Devanagari) and Hinglish keywords for this narrow domain only.
"""
from __future__ import annotations

import re

from ..schemas import MenuIntent, VisitDetails

DEVANAGARI = re.compile(r"[\u0900-\u097F]")

OPT_OUT = ["do not call", "don't call", "dont call", "stop calling", "never call", "call mat", "phone mat",
           "mat karna", "फोन मत", "कॉल मत", "call nahi karna", "remove my number"]
NOT_HOME = ["not be home", "won't be home", "wont be home", "not at home", "not home", "will not be there",
            "not available", "out of town", "ghar par nahi", "ghar pe nahi", "ghar nahi", "घर पर नहीं",
            "घर पे नहीं", "नहीं रहूंगा", "नहीं रहूंगी"]
URGENT = ["burning", "burnt", "smoke", "smoking", "spark", "shock", "current aa", "gas leak", "fire",
          "जलने", "धुआं", "धुंआ", "चिंगारी", "करंट", "jalne", "dhuan", "dhuaan"]
HEDGE = ["maybe", "may be", "not sure", "perhaps", "shayad", "शायद", "dekhte", "pata nahi", "पता नहीं", "i'll see"]
CANCEL = ["cancel", "don't come", "dont come", "no need", "mat aao", "मत आओ", "रद्द"]
RESCHEDULE = ["reschedule", "another time", "another day", "change the time", "later", "dusre din", "doosre"]
CONFIRM = ["yes", "confirm", "ok", "okay", "haan", "ha ", "हाँ", "हां", "theek hai", "ठीक है", "come tomorrow"]

APPLIANCES = {
    "AC": ["ac", "a.c", "air condition", "एसी", "ए.सी"],
    "refrigerator": ["fridge", "refrigerator", "फ्रिज", "freezer"],
    "washing_machine": ["washing machine", "washer", "वॉशिंग मशीन", "वाशिंग मशीन", "machine"],
    "microwave": ["microwave", "oven", "माइक्रोवेव"],
}
LANDMARK_MARKERS = ["near", "opposite", "behind", "next to", "beside", "in front of", "close to",
                    "ke paas", "ke saamne", "ke samne", "ke peeche", "के पास", "के सामने", "के पीछे"]


def _has(text: str, words: list[str]) -> bool:
    """True if any keyword occurs. Latin keywords must match whole words ("ac" must not hit "machine")."""
    t = f" {text.lower()} "
    for w in words:
        if w.isascii():
            if re.search(rf"(?<![a-z]){re.escape(w.strip())}(?![a-z])", t):
                return True
        elif w in t:
            return True
    return False


def detect_language(text: str) -> str:
    if DEVANAGARI.search(text):
        return "hi"
    hinglish = ["nahi", "hai", "kar", "raha", "aa jao", "baje", "subah", "ke ", "saamne", "theek", "mandir"]
    return "hinglish" if sum(w in text.lower() for w in hinglish) >= 2 else "en"


def parse_menu_speech(inputs: dict) -> MenuIntent:
    """Spoken reply at the 1/2/3 menu."""
    text = inputs["speech"]
    if _has(text, OPT_OUT):
        return MenuIntent(intent="opt_out", reason="Customer asked not to be called again")
    if _has(text, CANCEL):
        return MenuIntent(intent="cancel", reason="Customer asked to cancel")
    if _has(text, RESCHEDULE) or _has(text, NOT_HOME):
        return MenuIntent(intent="reschedule", reason="Customer wants a different time")
    if _has(text, CONFIRM):
        return MenuIntent(intent="confirm", reason="Customer agreed to the visit")
    return MenuIntent(intent="unclear", reason="Reply did not match confirm, cancel or reschedule")


def parse_slot(text: str) -> tuple[str, str]:
    """Return (preferred_slot, certainty) from a free-text time preference."""
    t = text.lower()
    certainty = "tentative" if _has(t, HEDGE) else "firm"
    if _has(t, ["any time", "anytime", "kabhi bhi", "कभी भी", "whenever"]):
        return "any", certainty
    # explicit clock hours: "9", "9 baje", "2 to 4", "9 से 11"
    m = re.search(r"\b(\d{1,2})(?:[:.]\d{2})?\s*(am|pm|baje|बजे)?", t)
    if m:
        h = int(m.group(1))
        suffix = m.group(2) or ""
        if suffix == "pm" and h < 12:
            h += 12
        elif suffix != "am" and 1 <= h <= 7:       # "2 baje", "4 to 6" -> afternoon
            h += 12
        for slot, (start, end) in {"S1": (9, 11), "S2": (11, 13), "S3": (14, 16), "S4": (16, 18)}.items():
            if start <= h < end:
                return slot, certainty
        if 13 <= h < 14:
            return "S3", certainty                  # lunch hour -> first afternoon slot
    if _has(t, ["after lunch", "afternoon", "lunch ke baad", "dopahar", "दोपहर", "post lunch"]):
        return "afternoon", certainty
    if _has(t, ["evening", "shaam", "शाम"]):
        return "evening", certainty
    if _has(t, ["morning", "subah", "सुबह", "before lunch"]):
        return "morning", certainty
    return "unclear", "tentative" if certainty == "tentative" else "none"


def _landmark(text: str) -> str | None:
    if _has(text, LANDMARK_MARKERS):
        return text.strip().rstrip(".")
    return None


def _question(text: str) -> str | None:
    if "?" in text or _has(text, ["how much", "kitna", "कितना", "what is the price", "cost", "charges"]):
        parts = re.split(r"(?<=[.!])\s+", text.strip())
        qs = [p for p in parts if "?" in p or _has(p, ["how much", "kitna", "कितना", "cost", "price"])]
        return (qs[-1] if qs else text).strip()
    return None


def extract_details(inputs: dict) -> VisitDetails:
    """Turn the customer's replies (problem, landmark, slot - in that order) into VisitDetails."""
    replies: list[str] = inputs["replies_list"]
    joined = " ".join(replies)
    problem_txt = replies[0] if replies else ""
    landmark = next((lm for r in replies[1:2] + replies[:1] + replies[2:] if (lm := _landmark(r))), None)
    if landmark is None and len(replies) >= 2:
        landmark = replies[1].strip()

    slot, certainty = "unclear", "none"
    for r in replies[2:]:                       # the slot answer and any clarification after it
        s, c = parse_slot(r)
        if s != "unclear":
            slot, certainty = s, c
        elif c == "tentative" and slot == "unclear":
            certainty = "tentative"
        elif c == "tentative":                  # "not sure yet, maybe" keeps an earlier window but hedges it
            certainty = "tentative"

    appliance = next((a for a, words in APPLIANCES.items() if _has(joined, words)), None)
    urgent = _has(joined, URGENT)
    question = next((q for r in replies if (q := _question(r))), None)
    problem = None
    if problem_txt and not _has(problem_txt, NOT_HOME):
        problem = re.split(r"(?<=[.!])\s+", problem_txt.strip())[0].rstrip(".")
        if question and problem.strip() == question.strip():
            problem = None
    return VisitDetails(
        language=detect_language(joined) if joined else inputs.get("language", "en"),
        appliance=appliance,
        problem=problem,
        landmark=landmark,
        preferred_slot=slot,
        slot_certainty=certainty,
        available_tomorrow=not _has(joined, NOT_HOME),
        urgent=urgent,
        urgent_reason=("Customer reports: " + problem_txt.strip()) if urgent else None,
        customer_question=question,
        opt_out=_has(joined, OPT_OUT),
    )
