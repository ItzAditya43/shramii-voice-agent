"""PostgreSQL schema (SQLAlchemy Core). The same metadata also creates the SQLite fallback.

`python -m voice_agent.run --show-db` prints the PostgreSQL DDL generated from this file;
a copy is in sql/schema.sql.
"""
from __future__ import annotations

from sqlalchemy import (JSON, Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey, Integer, MetaData,
                        String, Table, Text, Time, UniqueConstraint, false, func)

metadata = MetaData()

technicians = Table(
    "technicians", metadata,
    Column("id", String(8), primary_key=True),
    Column("name", String(80), nullable=False),
    Column("skills", JSON, nullable=False),                 # e.g. ["AC", "refrigerator"]
    Column("shift_slots", JSON, nullable=False),            # slots this technician works, e.g. ["S1","S2"]
)

slots = Table(
    "slots", metadata,
    Column("id", String(4), primary_key=True),              # S1..S4
    Column("start_time", Time, nullable=False),
    Column("end_time", Time, nullable=False),
    CheckConstraint("start_time < end_time", name="slot_time_order"),
)

customers = Table(
    "customers", metadata,
    Column("id", String(8), primary_key=True),
    Column("name", String(80), nullable=False),
    Column("phone", String(20), nullable=False, unique=True),
    Column("language", String(10), nullable=False, server_default="en"),
    Column("address", Text),
    Column("do_not_call", Boolean, nullable=False, server_default=false()),   # opt-out: never call again
    Column("opted_out_at", DateTime(timezone=True)),
)

visits = Table(
    "visits", metadata,
    Column("id", String(8), primary_key=True),
    Column("customer_id", String(8), ForeignKey("customers.id"), nullable=False),
    Column("visit_date", Date, nullable=False),
    Column("appliance", String(30), nullable=False),
    Column("issue", Text),
    Column("booked_slot_id", String(4), ForeignKey("slots.id"), nullable=False),
    Column("booked_technician_id", String(8), ForeignKey("technicians.id"), nullable=False),
    # booked | confirmed | cancelled | released_rebook | reschedule_requested | unconfirmed | needs_human
    Column("status", String(24), nullable=False, server_default="booked"),
    Column("updated_at", DateTime(timezone=True), server_default=func.now()),
    # The original booking can't double-book either.
    UniqueConstraint("visit_date", "booked_technician_id", "booked_slot_id", name="uq_booking_tech_slot"),
)

waiting_list = Table(
    "waiting_list", metadata,
    Column("id", String(8), primary_key=True),
    Column("customer_id", String(8), ForeignKey("customers.id"), nullable=False),
    Column("visit_date", Date, nullable=False),
    Column("appliance", String(30), nullable=False),
    Column("issue", Text),
    Column("preferred_window", String(12), nullable=False, server_default="any"),
    Column("added_at", DateTime(timezone=True), nullable=False),
    Column("status", String(16), nullable=False, server_default="waiting"),   # waiting | scheduled
)

call_responses = Table(
    "call_responses", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", String(40), nullable=False),
    Column("visit_id", String(8), ForeignKey("visits.id"), nullable=False),
    Column("customer_id", String(8), ForeignKey("customers.id"), nullable=False),
    Column("attempt", Integer, nullable=False),              # 1, 2, ... within this run
    Column("input_type", String(10), nullable=False),        # dtmf | speech | none | skipped
    Column("raw_input", Text),                               # "7", "Do not call me again", NULL for no answer
    Column("outcome", String(20), nullable=False),           # confirmed | cancelled | reschedule | no_answer | wrong_key | opt_out | unclear | skipped_opt_out
    Column("created_at", DateTime(timezone=True), server_default=func.now()),
    # Idempotency: a retried write of the same attempt is a no-op instead of a duplicate row.
    UniqueConstraint("run_id", "visit_id", "attempt", name="uq_call_attempt"),
)

schedule = Table(
    "schedule", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("schedule_date", Date, nullable=False),
    Column("technician_id", String(8), ForeignKey("technicians.id"), nullable=False),
    Column("slot_id", String(4), ForeignKey("slots.id"), nullable=False),
    Column("visit_id", String(8), ForeignKey("visits.id")),
    Column("waitlist_id", String(8), ForeignKey("waiting_list.id")),
    Column("status", String(16), nullable=False),            # confirmed | tentative | urgent | waitlist_offer | booked (not called)
    Column("needs_human", Boolean, nullable=False, server_default=false()),
    Column("reason", Text, nullable=False),
    Column("run_id", String(40)),
    # THE no-double-booking rule: one job per technician per slot per day.
    UniqueConstraint("schedule_date", "technician_id", "slot_id", name="uq_schedule_tech_slot"),
    # A visit / waiting-list request is scheduled at most once per day.
    UniqueConstraint("schedule_date", "visit_id", name="uq_schedule_visit"),
    UniqueConstraint("schedule_date", "waitlist_id", name="uq_schedule_waitlist"),
    # Each row is either a booked visit or a waiting-list customer, never both / neither.
    CheckConstraint("(visit_id IS NULL) <> (waitlist_id IS NULL)", name="one_job_source"),
)
