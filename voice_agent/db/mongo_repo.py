"""Document store: MongoDB for call transcripts, extracted JSON and agent decision logs.

Collections
  call_sessions  one document per call: transcript turns, extracted JSON, decision, handoff
  decision_logs  one document per scheduling decision (visit or waiting-list entry) with its reason
"""
from __future__ import annotations

from datetime import datetime, timezone

from pymongo import ASCENDING, MongoClient
from pymongo.database import Database

# The demo query: every call that was sent to a human.
HANDOFF_QUERY = {"handoff.required": True}
HANDOFF_PROJECTION = {"_id": 0, "visit_id": 1, "customer_name": 1, "call_outcome": 1,
                      "handoff.reason": 1, "handoff.priority": 1, "run_id": 1}


class MongoRepo:
    def __init__(self, db: Database, kind: str = "mongodb"):
        self.db = db
        self.kind = kind
        # Idempotency: one session document per (run, visit); re-saving updates it instead of duplicating.
        self.db.call_sessions.create_index([("run_id", ASCENDING), ("visit_id", ASCENDING)], unique=True)
        self.db.call_sessions.create_index([("handoff.required", ASCENDING)])
        self.db.decision_logs.create_index([("run_id", ASCENDING), ("subject_id", ASCENDING)], unique=True)

    @classmethod
    def connect(cls, url: str, db_name: str) -> "MongoRepo":
        client = MongoClient(url, serverSelectionTimeoutMS=2000)
        client.admin.command("ping")
        return cls(client[db_name])

    @classmethod
    def in_memory(cls, db_name: str = "shramii") -> "MongoRepo":
        import mongomock
        return cls(mongomock.MongoClient()[db_name], kind="mongomock (in-memory fallback)")

    def reset(self) -> None:
        self.db.call_sessions.delete_many({})
        self.db.decision_logs.delete_many({})

    def save_call_session(self, doc: dict) -> None:
        doc = {**doc, "saved_at": datetime.now(timezone.utc)}
        self.db.call_sessions.replace_one({"run_id": doc["run_id"], "visit_id": doc["visit_id"]}, doc, upsert=True)

    def log_decisions(self, run_id: str, decisions: list[dict]) -> None:
        for d in decisions:
            self.db.decision_logs.replace_one({"run_id": run_id, "subject_id": d["subject_id"]},
                                              {**d, "run_id": run_id, "logged_at": datetime.now(timezone.utc)},
                                              upsert=True)

    def handoff_cases(self, run_id: str | None = None) -> list[dict]:
        q = dict(HANDOFF_QUERY, **({"run_id": run_id} if run_id else {}))
        return list(self.db.call_sessions.find(q, HANDOFF_PROJECTION).sort("visit_id", ASCENDING))

    def session(self, visit_id: str, run_id: str | None = None) -> dict | None:
        q = {"visit_id": visit_id, **({"run_id": run_id} if run_id else {})}
        return self.db.call_sessions.find_one(q, {"_id": 0}, sort=[("saved_at", -1)])
