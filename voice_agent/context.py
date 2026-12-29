"""Run-time dependencies handed to every graph node through LangGraph's `context` (not stored in state)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .channel import Channel
from .db import MongoRepo, SqlRepo


@dataclass
class AgentContext:
    sql: SqlRepo
    mongo: MongoRepo
    channel: Channel
    visit_date: date
    max_dials: int = 2           # retry a no-answer call once
    max_menu_tries: int = 2      # replay the menu once after a wrong key
