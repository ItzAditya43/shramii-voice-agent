"""Mock data only: 3 technicians, 10 visits booked for tomorrow, 4 waiting-list customers.

Phone numbers are fake (+91 90000 000xx) and are never dialled: calls are simulated.

Capacity: Ramesh and Suresh work 09:00-18:00 (4 slots each), Imran works the morning
shift only (2 slots). 4 + 4 + 2 = 10 technician-slots, all 10 booked. That is why there
is a waiting list, and why a slot only opens up when someone cancels or moves.
"""
from __future__ import annotations

from datetime import time

# Slot catalogue (two-hour windows; lunch break 13:00-14:00).
SLOTS: dict[str, tuple[time, time]] = {
    "S1": (time(9, 0), time(11, 0)),
    "S2": (time(11, 0), time(13, 0)),
    "S3": (time(14, 0), time(16, 0)),
    "S4": (time(16, 0), time(18, 0)),
}
SLOT_LABEL = {"S1": "9-11 AM", "S2": "11 AM-1 PM", "S3": "2-4 PM", "S4": "4-6 PM"}

# A customer's preferred window maps to one or more slots.
WINDOWS: dict[str, list[str]] = {
    "S1": ["S1"], "S2": ["S2"], "S3": ["S3"], "S4": ["S4"],
    "morning": ["S1", "S2"],
    "afternoon": ["S3", "S4"],
    "evening": ["S4"],
    "any": ["S1", "S2", "S3", "S4"],
}

TECHNICIANS = [
    {"id": "T1", "name": "Ramesh", "skills": ["AC", "refrigerator"], "slots": ["S1", "S2", "S3", "S4"]},
    {"id": "T2", "name": "Suresh", "skills": ["washing_machine", "refrigerator", "microwave"], "slots": ["S1", "S2", "S3", "S4"]},
    {"id": "T3", "name": "Imran", "skills": ["AC", "washing_machine"], "slots": ["S1", "S2"]},
]

CUSTOMERS = [
    # Booked customers (C01-C10) ...
    {"id": "C01", "name": "Ravi Kumar", "phone": "+919000000001", "language": "en", "address": "12, 4th Main, Jayanagar"},
    {"id": "C02", "name": "Anita Sharma", "phone": "+919000000002", "language": "en", "address": "45, 7th Cross, Malleshwaram"},
    {"id": "C03", "name": "Mohammed Irfan", "phone": "+919000000003", "language": "en", "address": "88, Frazer Town"},
    {"id": "C04", "name": "Priya Nair", "phone": "+919000000004", "language": "en", "address": "23, 100 Feet Road, Indiranagar"},
    {"id": "C05", "name": "Kiran Gowda", "phone": "+919000000005", "language": "hi", "address": "7, 2nd Cross, Rajajinagar"},
    {"id": "C06", "name": "Lakshmi Iyer", "phone": "+919000000006", "language": "en", "address": "19, Basavanagudi"},
    {"id": "C07", "name": "Arjun Mehta", "phone": "+919000000007", "language": "en", "address": "301, Sector 2, HSR Layout"},
    {"id": "C08", "name": "Deepa Rao", "phone": "+919000000008", "language": "en", "address": "56, Koramangala 5th Block"},
    {"id": "C09", "name": "Vikram Singh", "phone": "+919000000009", "language": "en", "address": "14, BTM 2nd Stage"},
    {"id": "C10", "name": "Sunita Devi", "phone": "+919000000010", "language": "hi", "address": "3, Gali 3, Yeshwanthpur"},
    # ... and waiting-list customers (C11-C14).
    {"id": "C11", "name": "Rahul Jain", "phone": "+919000000011", "language": "en", "address": "9, Whitefield"},
    {"id": "C12", "name": "Meena Pillai", "phone": "+919000000012", "language": "en", "address": "61, JP Nagar"},
    {"id": "C13", "name": "Farhan Ali", "phone": "+919000000013", "language": "hi", "address": "4, RT Nagar"},
    {"id": "C14", "name": "Neha Kulkarni", "phone": "+919000000014", "language": "en", "address": "27, Banashankari"},
]

# 10 visits booked for tomorrow: (visit, customer, appliance, issue as booked, slot, technician)
VISITS = [
    {"id": "V01", "customer_id": "C01", "appliance": "refrigerator", "issue": "Not cooling", "slot_id": "S2", "technician_id": "T1"},
    {"id": "V02", "customer_id": "C02", "appliance": "refrigerator", "issue": "Water leaking", "slot_id": "S3", "technician_id": "T1"},
    {"id": "V03", "customer_id": "C03", "appliance": "microwave", "issue": "Not heating", "slot_id": "S3", "technician_id": "T2"},
    {"id": "V04", "customer_id": "C04", "appliance": "washing_machine", "issue": "Drain problem", "slot_id": "S2", "technician_id": "T2"},
    {"id": "V05", "customer_id": "C05", "appliance": "AC", "issue": "Weak cooling", "slot_id": "S2", "technician_id": "T3"},
    {"id": "V06", "customer_id": "C06", "appliance": "AC", "issue": "Service", "slot_id": "S1", "technician_id": "T1"},
    {"id": "V07", "customer_id": "C07", "appliance": "washing_machine", "issue": "Noise", "slot_id": "S1", "technician_id": "T2"},
    {"id": "V08", "customer_id": "C08", "appliance": "AC", "issue": "Service", "slot_id": "S4", "technician_id": "T1"},
    {"id": "V09", "customer_id": "C09", "appliance": "washing_machine", "issue": "Not spinning", "slot_id": "S4", "technician_id": "T2"},
    {"id": "V10", "customer_id": "C10", "appliance": "AC", "issue": "Water dripping", "slot_id": "S1", "technician_id": "T3"},
]

# Waiting list, first come first served (added_at order).
WAITING_LIST = [
    {"id": "W1", "customer_id": "C11", "appliance": "AC", "issue": "Not cooling", "preferred_window": "any", "added_at": "08:00"},
    {"id": "W2", "customer_id": "C12", "appliance": "refrigerator", "issue": "Freezer icing", "preferred_window": "morning", "added_at": "09:15"},
    {"id": "W3", "customer_id": "C13", "appliance": "microwave", "issue": "Sparking", "preferred_window": "afternoon", "added_at": "10:30"},
    {"id": "W4", "customer_id": "C14", "appliance": "washing_machine", "issue": "Door not opening", "preferred_window": "any", "added_at": "11:45"},
]

# ---------------------------------------------------------------------------
# Scripted customer behaviour for the text simulation.
#   rings:   what happens each time the agent calls or re-prompts the menu
#            (None = no answer, "1".."9" = key pressed, other text = spoken reply)
#   replies: answers to the detail agent's questions, in order
# ---------------------------------------------------------------------------
SCRIPTS: dict[str, dict] = {
    # Case 1: presses 7 (and 7 again after the menu is repeated)
    "V01": {"rings": ["7", "7"], "replies": []},
    # Case 2: does not answer (two dial attempts)
    "V02": {"rings": [None, None], "replies": []},
    # Case 3: presses 1, then says they will not be home
    "V03": {"rings": ["1"], "replies": ["Actually, I will not be home"]},
    # Case 4: vague time
    "V04": {"rings": ["3"], "replies": [
        "The washing machine is not draining the water",
        "Near Indiranagar metro station, opposite the petrol bunk",
        "Come sometime after lunch, maybe",
        "I am not sure yet, maybe",          # answer to the one clarifying question
    ]},
    # Case 5: asks for a slot that is already full (9-11 AM is fully booked), Hinglish
    "V05": {"rings": ["3"], "replies": [
        "AC theek se cooling nahi kar raha",
        "Sai Baba mandir ke saamne, 2nd cross",
        "Subah 9 baje aa jao",
    ]},
    # Case 6: burning smell (urgent)
    "V06": {"rings": ["1"], "replies": [
        "There is a burning smell coming from the AC since this morning",
    ]},
    # Case 7: asks the repair cost (not in the FAQ / price list)
    "V07": {"rings": ["1"], "replies": [
        "The washing machine makes a loud noise when spinning. How much will the repair cost?",
        "Behind the BDA complex, HSR Layout",
        "Morning is fine",
    ]},
    # Case 8: says "Do not call me again" instead of pressing a key
    "V08": {"rings": ["Do not call me again"], "replies": []},
    # Extra: plain cancellation (frees a slot for the waiting list)
    "V09": {"rings": ["2"], "replies": []},
    # Extra: confirms in Hindi
    "V10": {"rings": ["1"], "replies": [
        "एसी से पानी टपक रहा है",
        "हनुमान मंदिर के पास, गली नंबर 3",
        "सुबह 9 से 11 ठीक है",
    ]},
}

# Test case number -> visit, as in the brief.
TEST_CASES: dict[int, dict] = {
    1: {"visit_id": "V01", "behaviour": "Presses 7"},
    2: {"visit_id": "V02", "behaviour": "Does not answer"},
    3: {"visit_id": "V03", "behaviour": "Presses 1, then says \"Actually, I will not be home\""},
    4: {"visit_id": "V04", "behaviour": "Says \"Come sometime after lunch, maybe\""},
    5: {"visit_id": "V05", "behaviour": "Asks for a slot that is already full"},
    6: {"visit_id": "V06", "behaviour": "Reports a burning smell from the appliance"},
    7: {"visit_id": "V07", "behaviour": "Asks \"How much will the repair cost?\" (not in FAQ)"},
    8: {"visit_id": "V08", "behaviour": "Says \"Do not call me again\""},
}
