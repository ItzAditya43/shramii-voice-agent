# Integration design: plugging the voice agent into an existing booking platform

This is a design, not code. The repo already has the agent, the two databases and the schedule logic. This page shows how they would connect to a real booking platform and a real telephony provider.

![Integration diagram](integration_diagram.png)

(Source: `integration_diagram.dot`. Agent flow inside the service: `flow_diagram.png`.)

## Flow, step by step

```mermaid
sequenceDiagram
    autonumber
    participant BP as Booking platform
    participant AG as Voice agent API
    participant Q as Job queue
    participant W as LangGraph worker
    participant T as Telephony (Exotel/Twilio)
    participant H as Ops dashboard (human)
    BP->>AG: POST /v1/call-campaigns {date, visits[]}  (Idempotency-Key)
    AG->>Q: one call job per visit (key = visit_id:date)
    Q->>W: job
    W->>W: skip if customer.do_not_call
    W->>T: POST /calls (TTS menu, status + gather callbacks)
    T-->>AG: webhook call.status = no-answer / answered
    T-->>AG: webhook gather {digits: "1"} or {speech: "..."}
    AG->>W: resume the graph for this call (thread_id = call job id)
    W->>W: detail agent -> JSON, RAG answer, decision
    W-->>BP: webhook booking.confirmed / cancelled / reschedule_requested / slot.freed
    W-->>H: handoff.created (urgent first) and the graph pauses (interrupt)
    H->>AG: POST /v1/handoffs/{id}/resolve {action, note}
    AG->>W: Command(resume=...) and the graph continues
    W-->>BP: schedule.published {date, rows[]}  (after the calling window closes)
```

## APIs

| Direction | Endpoint | Purpose |
|---|---|---|
| Platform → agent | `POST /v1/call-campaigns` | Tomorrow's visits (id, customer, phone, language, appliance, slot, technician). Sent at 17:00, `Idempotency-Key` header. |
| Platform → agent | `POST /v1/waiting-list/sync` | Current waiting list (FIFO, appliance, preferred window). |
| Agent → platform | `GET /v1/technicians?date=` | Shifts and skills (read-only). |
| Agent → telephony | `POST /calls` | Start a call with TTS prompt and callback URLs. Max 2 dials per visit, 30 min apart, only 09:00-21:00. |
| Telephony → agent | `POST /webhooks/telephony/{status,gather}` | Answered / no-answer / busy / DTMF digits / speech-to-text. Signature checked. |
| Ops → agent | `POST /v1/handoffs/{id}/resolve` | Human decision. Resumes the paused LangGraph thread. |
| Agent → platform | `PUT /v1/schedules/{date}` | Final schedule, as one versioned document. |

**Webhooks from agent to platform** (signed with HMAC, each carries an `event_id` and `version`): `booking.confirmed`, `booking.cancelled`, `booking.reschedule_requested`, `booking.released_rebook`, `slot.freed`, `waitlist.offered`, `customer.opted_out`, `handoff.created`, `schedule.published`.

## Database tables

**PostgreSQL (source of truth for bookings and anything with a rule):** these already exist in the repo: `customers` (with `do_not_call`), `technicians`, `slots`, `visits`, `waiting_list`, `call_responses`, `schedule` (`UNIQUE (schedule_date, technician_id, slot_id)`). Production would add:

- `call_jobs` (id, visit_id, attempt, status, next_attempt_at, idempotency_key UNIQUE, last_error)
- `handoffs` (id, visit_id, priority, reason, status open/resolved, assignee, resolved_at)
- `outbox_events` (id, event_type, payload JSONB, created_at, sent_at): written in the same transaction as the change it announces
- `webhook_inbox` (event_id PRIMARY KEY, received_at): ids of telephony events already handled, so a repeat is ignored

**MongoDB (one document per call, shape changes freely):** `call_sessions` (transcript turns, extracted JSON, RAG result, decision, handoff, model used) and `decision_logs` (one document per scheduling decision with its reason). Index: `handoff.required`.

## Failure handling

| Risk | What happens |
|---|---|
| **Timeouts** | LLM call 30 s, telephony API 10 s, DB 3 s connect. A call with no webhook within 3 minutes is marked `no_answer` by a sweeper job. |
| **Retries** | Exponential backoff with jitter: LLM 3 tries (LangChain `with_retry`, plus a client-side rate limiter for Groq 429s), telephony and outbound webhooks 5 tries (1 s → 5 min). No-answer: one redial after 30 min. |
| **LLM down** | After retries, the rule-based parser answers (`with_fallbacks`), so calls continue. Each fallback is logged and counted. |
| **Idempotency** | `Idempotency-Key` on campaign creation. `call_jobs.idempotency_key` UNIQUE. `call_responses UNIQUE (run_id, visit_id, attempt)`. `webhook_inbox` dedupes telephony events. Mongo upserts on `(run_id, visit_id)`. A repeat delivery does nothing. |
| **Double booking** | The allocator never reuses a cell, and the database `UNIQUE (date, technician, slot)` refuses a second insert anyway. A rejected insert is logged and goes to a human. |
| **Dead-letter queue** | A job or outbound event that fails all retries goes to the DLQ with the error. The ops dashboard shows it, and a person can replay or close it. Nothing is dropped silently. |
| **Lost events / ordering** | Outbox pattern: state change and event commit together. Each event has a `version`, so the platform ignores older updates. A nightly job compares bookings with the schedule and fixes any drift. |
| **Human never answers** | Open handoffs older than 2 hours escalate. Urgent (safety) handoffs page the team lead at once. Unconfirmed slots are released to the waiting list at the cut-off (e.g. 20:00). |
| **Compliance** | `do_not_call` is checked before every dial. Calls only 09:00-21:00. Opted-out customers get an SMS, never a call. Transcripts follow a retention limit. Phone numbers are masked in logs and traces. |
