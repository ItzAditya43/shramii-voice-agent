"""Relational store: PostgreSQL in normal runs, SQLite only as a fallback / for fast tests."""
from __future__ import annotations

from datetime import date, datetime, time, timezone
from pathlib import Path

from sqlalchemy import Engine, create_engine, delete, insert, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateTable

from .. import mock_data as md
from . import models as m

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"
SCHEDULE_QUERY = (SQL_DIR / "schedule_by_technician.sql").read_text(encoding="utf-8")


class DoubleBookingError(Exception):
    """Raised when a technician slot is already taken (the UNIQUE constraint fired)."""


class SqlRepo:
    def __init__(self, engine: Engine):
        self.engine = engine
        self.kind = engine.dialect.name           # "postgresql" or "sqlite"

    @classmethod
    def connect(cls, url: str) -> "SqlRepo":
        engine = create_engine(url, pool_pre_ping=True, connect_args=_connect_args(url))
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
        return cls(engine)

    # ---------------------------------------------------------------- setup
    def reset_and_seed(self, visit_date: date) -> None:
        """Drop and recreate all tables, then load the mock data for `visit_date`."""
        m.metadata.drop_all(self.engine)
        m.metadata.create_all(self.engine)
        added = lambda hhmm: datetime.combine(visit_date, time.fromisoformat(hhmm), tzinfo=timezone.utc)
        with self.engine.begin() as c:
            c.execute(insert(m.slots), [{"id": k, "start_time": s, "end_time": e} for k, (s, e) in md.SLOTS.items()])
            c.execute(insert(m.technicians), [{"id": t["id"], "name": t["name"], "skills": t["skills"],
                                               "shift_slots": t["slots"]} for t in md.TECHNICIANS])
            c.execute(insert(m.customers), [{**cu, "do_not_call": False} for cu in md.CUSTOMERS])
            c.execute(insert(m.visits), [{"id": v["id"], "customer_id": v["customer_id"], "visit_date": visit_date,
                                          "appliance": v["appliance"], "issue": v["issue"],
                                          "booked_slot_id": v["slot_id"], "booked_technician_id": v["technician_id"],
                                          "status": "booked"} for v in md.VISITS])
            c.execute(insert(m.waiting_list), [{"id": w["id"], "customer_id": w["customer_id"], "visit_date": visit_date,
                                                "appliance": w["appliance"], "issue": w["issue"],
                                                "preferred_window": w["preferred_window"],
                                                "added_at": added(w["added_at"])} for w in md.WAITING_LIST])

    def ddl(self) -> str:
        """CREATE TABLE statements for this database's dialect."""
        return "\n".join(str(CreateTable(t).compile(self.engine)).strip() + ";\n" for t in m.metadata.sorted_tables)

    # ---------------------------------------------------------------- reads
    def technicians(self) -> list[dict]:
        with self.engine.connect() as c:
            return [dict(r._mapping) for r in c.execute(select(m.technicians).order_by(m.technicians.c.id))]

    def visits(self, visit_date: date) -> list[dict]:
        q = (select(m.visits, m.customers.c.name.label("customer_name"), m.customers.c.language,
                    m.customers.c.do_not_call)
             .join(m.customers, m.customers.c.id == m.visits.c.customer_id)
             .where(m.visits.c.visit_date == visit_date).order_by(m.visits.c.id))
        with self.engine.connect() as c:
            return [dict(r._mapping) for r in c.execute(q)]

    def visit(self, visit_id: str) -> dict:
        q = (select(m.visits, m.customers.c.name.label("customer_name"), m.customers.c.language,
                    m.customers.c.do_not_call, m.customers.c.phone)
             .join(m.customers, m.customers.c.id == m.visits.c.customer_id).where(m.visits.c.id == visit_id))
        with self.engine.connect() as c:
            row = c.execute(q).first()
        if row is None:
            raise KeyError(visit_id)
        return dict(row._mapping)

    def waiting_list(self, visit_date: date) -> list[dict]:
        q = (select(m.waiting_list, m.customers.c.name.label("customer_name"))
             .join(m.customers, m.customers.c.id == m.waiting_list.c.customer_id)
             .where(m.waiting_list.c.visit_date == visit_date).order_by(m.waiting_list.c.added_at))
        with self.engine.connect() as c:
            return [dict(r._mapping) for r in c.execute(q)]

    def is_do_not_call(self, customer_id: str) -> bool:
        with self.engine.connect() as c:
            return bool(c.execute(select(m.customers.c.do_not_call).where(m.customers.c.id == customer_id)).scalar())

    def call_responses(self, run_id: str | None = None) -> list[dict]:
        q = select(m.call_responses).order_by(m.call_responses.c.id)
        if run_id:
            q = q.where(m.call_responses.c.run_id == run_id)
        with self.engine.connect() as c:
            return [dict(r._mapping) for r in c.execute(q)]

    # ---------------------------------------------------------------- writes
    def record_call_response(self, run_id: str, visit_id: str, customer_id: str, attempt: int,
                             input_type: str, raw_input: str | None, outcome: str) -> bool:
        """Insert one call attempt. Returns False if this exact attempt was already stored (idempotent retry)."""
        try:
            with self.engine.begin() as c:
                c.execute(insert(m.call_responses).values(run_id=run_id, visit_id=visit_id, customer_id=customer_id,
                                                          attempt=attempt, input_type=input_type,
                                                          raw_input=raw_input, outcome=outcome))
            return True
        except IntegrityError:
            return False

    def set_opt_out(self, customer_id: str) -> None:
        with self.engine.begin() as c:
            c.execute(update(m.customers).where(m.customers.c.id == customer_id)
                      .values(do_not_call=True, opted_out_at=datetime.now(timezone.utc)))

    def set_visit_status(self, visit_id: str, status: str) -> None:
        with self.engine.begin() as c:
            c.execute(update(m.visits).where(m.visits.c.id == visit_id)
                      .values(status=status, updated_at=datetime.now(timezone.utc)))

    def book(self, schedule_date: date, technician_id: str, slot_id: str, *, visit_id: str | None = None,
             waitlist_id: str | None = None, status: str, needs_human: bool, reason: str, run_id: str) -> None:
        """Book one technician slot. The database refuses a second booking of the same slot."""
        try:
            with self.engine.begin() as c:
                c.execute(insert(m.schedule).values(schedule_date=schedule_date, technician_id=technician_id,
                                                    slot_id=slot_id, visit_id=visit_id, waitlist_id=waitlist_id,
                                                    status=status, needs_human=needs_human, reason=reason,
                                                    run_id=run_id))
                if waitlist_id:
                    c.execute(update(m.waiting_list).where(m.waiting_list.c.id == waitlist_id)
                              .values(status="scheduled"))
        except IntegrityError as e:
            raise DoubleBookingError(f"{technician_id} {slot_id} on {schedule_date} is already booked") from e

    def clear_schedule(self, schedule_date: date) -> None:
        with self.engine.begin() as c:
            c.execute(delete(m.schedule).where(m.schedule.c.schedule_date == schedule_date))
            c.execute(update(m.waiting_list).where(m.waiting_list.c.visit_date == schedule_date)
                      .values(status="waiting"))

    def schedule_by_technician(self, schedule_date: date) -> list[dict]:
        """The demo query in sql/schedule_by_technician.sql."""
        with self.engine.connect() as c:
            return [dict(r._mapping) for r in c.execute(text(SCHEDULE_QUERY), {"d": schedule_date})]


def _connect_args(url: str) -> dict:
    if url.startswith("postgresql"):
        return {"connect_timeout": 3}
    return {}
