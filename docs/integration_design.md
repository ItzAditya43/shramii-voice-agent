# Integration design: voice agent + existing booking platform

![Integration diagram](integration_diagram.png)

**APIs.** Platform → agent: `POST /v1/call-campaigns` (tomorrow's visits, sent 17:00, `Idempotency-Key`),
`POST /v1/waiting-list/sync`. Agent → telephony: `POST /calls`. Ops → agent: `POST /v1/handoffs/{id}/resolve`
(resumes the paused graph). Agent → platform: `PUT /v1/schedules/{date}`.

**Webhooks.** Telephony → agent: call status and gather (key pressed or speech), signature checked. Agent → platform:
`booking.confirmed` / `.cancelled` / `.reschedule_requested`, `slot.freed`, `handoff.created`, `schedule.published`,
signed, each with an `event_id` and `version`.

**Database tables.** PostgreSQL (in this repo): `customers`, `technicians`, `slots`, `visits`, `waiting_list`,
`call_responses`, `schedule` with `UNIQUE (date, technician, slot)`. Production adds `call_jobs`, `handoffs`,
`outbox_events`, `webhook_inbox`. MongoDB: `call_sessions`, `decision_logs`.

**Failure handling**

| Failure | Response |
|---|---|
| Timeouts and retries | LLM 30 s, 3 tries with backoff; then rule-based fallback. Telephony 10 s, 5 tries. |
| No answer | One redial after 30 min, then hold the slot and hand to a human. Calls only 09:00–21:00. |
| Repeated or late events | Idempotency keys; handled event ids kept in `webhook_inbox`; `version` rejects older updates. |
| Lost events | Outbox: the change and its event commit in one transaction. |
| Job fails every retry | Dead-letter queue, shown on the ops dashboard to replay or close. |
| Double booking | Allocator never reuses a cell, and the database constraint refuses a second insert. |
| No human response | Escalate after 2 h; safety cases page the team lead at once. |
| Opt-out | `do_not_call` checked before every dial; SMS only afterwards. |

Sequence diagram and fuller notes: [appendix](integration_design_appendix.md).
