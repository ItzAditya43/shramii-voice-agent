"""Deterministic slot allocation used by the decision agent.

Scheduling must never be "creative", so it is plain code, not an LLM: a grid of
(slot, technician) cells, filled in a fixed order. The database UNIQUE constraint is the
final guard against double booking.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .mock_data import SLOT_LABEL, WINDOWS

SLOT_ORDER = ["S1", "S2", "S3", "S4"]
RELEASED = {"cancelled", "released_rebook"}       # visit statuses that free their booked cell


@dataclass
class Grid:
    techs: list[dict]
    cells: dict[tuple[str, str], str | None] = field(default_factory=dict)  # (slot, tech) -> job id
    freed_by: dict[tuple[str, str], str] = field(default_factory=dict)       # who released a cell

    def __post_init__(self):
        for t in self.techs:
            for s in t["shift_slots"]:
                self.cells[(s, t["id"])] = None
        self.names = {t["id"]: t["name"] for t in self.techs}
        self.skills = {t["id"]: set(t["skills"]) for t in self.techs}

    def place(self, slot: str, tech: str, job: str) -> None:
        assert self.cells.get((slot, tech), "missing") is None, f"{slot}/{tech} not free"
        self.cells[(slot, tech)] = job

    def release(self, slot: str, tech: str, by: str) -> None:
        self.cells[(slot, tech)] = None
        self.freed_by[(slot, tech)] = by

    def find(self, appliance: str, window: str, prefer_tech: str | None = None) -> tuple[str, str] | None:
        """Earliest free cell in `window` with a technician who repairs `appliance`."""
        for slot in sorted(WINDOWS.get(window, []), key=SLOT_ORDER.index):
            techs = sorted(self.skills, key=lambda t: (t != prefer_tech, t))
            for tech in techs:
                if (slot, tech) in self.cells and self.cells[(slot, tech)] is None and appliance in self.skills[tech]:
                    return slot, tech
        return None

    def capacity(self, appliance: str, slot: str) -> int:
        return sum(1 for (s, t) in self.cells if s == slot and appliance in self.skills[t])


def live_grid(techs: list[dict], visits: list[dict], exclude: str | None = None) -> Grid:
    """Grid as the bookings stand right now (used during a call to answer 'is that slot free?')."""
    g = Grid(techs)
    for v in visits:
        if v["id"] != exclude and v["status"] not in RELEASED:
            g.cells[(v["booked_slot_id"], v["booked_technician_id"])] = v["id"]
    return g


def window_available(techs: list[dict], visits: list[dict], visit: dict, window: str) -> tuple[bool, str | None]:
    """Can `visit` move into `window`? Returns (available, first free slot)."""
    if visit["booked_slot_id"] in WINDOWS.get(window, []):
        return True, visit["booked_slot_id"]
    cell = live_grid(techs, visits, exclude=visit["id"]).find(visit["appliance"], window, visit["booked_technician_id"])
    return (cell is not None), (cell[0] if cell else None)


def label(slot: str, tech_name: str) -> str:
    return f"{slot} {SLOT_LABEL[slot]} with {tech_name}"
