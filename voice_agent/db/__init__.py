"""Database connections with a clean fallback when Docker / the servers are not running."""
from __future__ import annotations

import logging
from pathlib import Path

from ..config import Settings
from .mongo_repo import MongoRepo
from .sql_repo import DoubleBookingError, SqlRepo

log = logging.getLogger(__name__)
FALLBACK_SQLITE = Path(__file__).resolve().parents[2] / ".local" / "fallback.sqlite"

__all__ = ["connect_repos", "SqlRepo", "MongoRepo", "DoubleBookingError"]


def connect_repos(settings: Settings) -> tuple[SqlRepo, MongoRepo, list[str]]:
    """Connect to PostgreSQL and MongoDB; fall back to SQLite / in-memory Mongo if allowed."""
    notes: list[str] = []
    try:
        sql = SqlRepo.connect(settings.postgres_url)
    except Exception as e:  # noqa: BLE001 - any connection failure
        if not settings.db_fallback:
            raise
        FALLBACK_SQLITE.parent.mkdir(exist_ok=True)
        sql = SqlRepo.connect(f"sqlite:///{FALLBACK_SQLITE}")
        notes.append(f"PostgreSQL unreachable ({type(e).__name__}); using SQLite fallback {FALLBACK_SQLITE}")
    try:
        mongo = MongoRepo.connect(settings.mongo_url, settings.mongo_db)
    except Exception as e:  # noqa: BLE001
        if not settings.db_fallback:
            raise
        mongo = MongoRepo.in_memory(settings.mongo_db)
        notes.append(f"MongoDB unreachable ({type(e).__name__}); using in-memory mongomock fallback")
    for n in notes:
        log.warning(n)
    return sql, mongo, notes
