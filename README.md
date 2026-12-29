# Voice AI agent for repair-visit confirmation (Shramii AI/ML intern assignment)

A home appliance repair service has **10 visits booked for tomorrow, 3 technicians and 4 customers on a waiting list** (mock data). This system phones each customer (text simulation), confirms the visit, collects details in Hindi or English, and builds tomorrow's technician schedule. Unclear and urgent cases go to a human.

- **Calling agent**: "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule." It replies to each choice and saves every response, including no answer and wrong keys.
- **Detail agent**: asks for the appliance problem, an address landmark and a preferred time. It accepts free text in English, Hindi (Devanagari) or Hinglish and turns it into JSON with a Pydantic schema (LangChain structured output). It answers questions from a FAQ/price list (RAG), and if the answer isn't there it says so.
- **Decision agent**: keeps, moves, releases or holds each visit, fills freed slots from the waiting list and sends unclear or urgent cases to a human. Every decision has a one-line reason.
- **Integration design**: [`docs/integration_design.md`](docs/integration_design.md) covers the APIs, webhooks, tables and failure handling.

Results for the 8 test cases: [`results/test_cases.md`](results/test_cases.md) (offline, reproducible), plus the same run with real LLMs: [`results/test_cases_groq.md`](results/test_cases_groq.md) and [`results/test_cases_gemini.md`](results/test_cases_gemini.md).

## Setup

Requires Python 3.12+ and Docker (for PostgreSQL 17 and MongoDB 7).

```bash
python -m venv .venv && source .venv/bin/activate      # or: uv venv --python 3.12 .venv
pip install -r requirements.txt                       # exact full set: requirements.lock.txt
cp .env.example .env                                  # add GROQ_API_KEY and/or GEMINI_API_KEY (free tiers)
docker compose up -d                                  # Postgres on :5432, Mongo on :27017
```

If you have no API key, set `LLM_PROVIDER=offline` and the rule-based parsers do the language steps. If Docker isn't running, the code falls back to a SQLite file plus in-memory MongoDB (mongomock) and prints a warning (`DB_FALLBACK=1`; set it to 0 to fail instead).

## Run

```bash
python -m voice_agent.run --all-cases                 # 10 calls (8 test cases + 2 extra), schedule, results files
python -m voice_agent.run --all-cases --provider offline   # deterministic, no network
python -m voice_agent.run --case 4 --case 6           # selected test cases only
python -m voice_agent.run --interactive --visit V07   # you play the customer, then the human agent
python -m voice_agent.run --show-db                   # Postgres schema, schedule SQL query, a Mongo doc, handoff query
pytest                                                # 225 tests: 8 cases, double booking, RAG, interrupt, JSONL
```

Options: `--provider groq|gemini|offline`, `--model NAME`, `--no-fallback` (fail rather than use rules), `--date YYYY-MM-DD` (default: tomorrow).

## Architecture

![Agent flow](docs/flow_diagram.png)

One graph run is one calling session. `next_visit` takes a visit off the queue, the three agents handle it, `record_outcome` stores it, and the loop goes on. When the queue is empty, `build_schedule` builds tomorrow's schedule. The auto-generated LangGraph diagram is in [`docs/langgraph.mmd`](docs/langgraph.mmd).

| Requirement | Where and how |
|---|---|
| **LangGraph**: 3 agents, state, conditional routing, human handoff | `voice_agent/graph.py`. `DayState` / `VisitWork` are TypedDicts (`state.py`) with an `operator.add` reducer for outcomes. Conditional edges: redial on no answer, replay the menu on a wrong key, go to details or straight to the decision, RAG if a question was asked, clarify if the time is vague, human if needed. `human_handoff` calls `interrupt()`, so the graph really pauses (with an `InMemorySaver` checkpointer) and resumes with `Command(resume=...)` (`runner.py`). Dependencies (DB repos, phone channel) are passed as LangGraph runtime `context`, not stored in state. |
| **LangChain**: model calls, prompts, structured output | `llm.py`. `ChatPromptTemplate \| ChatGroq/ChatGoogleGenerativeAI.with_structured_output(PydanticModel)`, then `.with_retry()` (exponential backoff and jitter), then `.with_fallbacks([rules])`. An `InMemoryRateLimiter` keeps under the free-tier limits (Groq 429s). Three structured steps: `menu_intent` (speech at the menu), `extract_details` (`VisitDetails`), `faq_answer` (`FaqAnswer`). |
| **RAG** | `rag/`. FAQ (`faq.md`) and price list (`price_list.md`) are split into Documents. A LangChain `BaseRetriever` runs BM25+ (`rank_bm25`), and the LLM answers only from the retrieved context with `found: bool`. If `found=false`, the agent says it doesn't know and the case goes to a human. Safety advice for urgent cases (case 6) also comes from the FAQ. |
| **LangSmith** | Set `LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT`. Every run is one trace (`@traceable` parent, with graph invokes and resumes nested). Each run carries run id, model and visits as metadata. |
| **No double booking** | `schedule` has `UNIQUE (schedule_date, technician_id, slot_id)`, plus `UNIQUE (schedule_date, visit_id)` and a CHECK that a row is a visit or a waiting-list entry. The allocator (`scheduling.py`, `agents/decision.py::allocate`) never reuses a cell, and the DB rejects it anyway (`DoubleBookingError`). Tested with 200 random decision mixes. |

### Modules

```
voice_agent/
  run.py          CLI                         runner.py   runs the graph, resumes interrupts, one trace per run
  graph.py        LangGraph wiring            state.py    typed state
  agents/calling.py  agent 1                  agents/detail.py  agent 2 (+ RAG node, clarify)
  agents/decision.py agent 3 + allocator      agents/rules.py   deterministic EN/HI/Hinglish parsers
  llm.py          provider, retry, fallback   schemas.py  Pydantic: MenuIntent, VisitDetails, FaqAnswer
  rag/            retriever.py, qa.py, data/faq.md, data/price_list.md
  db/             models.py (schema), sql_repo.py (Postgres/SQLite), mongo_repo.py
  scheduling.py   slot grid                   channel.py  phone line: scripted customers or keyboard
  messages.py     what the agent says (EN/HI) mock_data.py  technicians, customers, visits, waiting list, scripts
sql/schema.sql, sql/schedule_by_technician.sql, docs/mongo_queries.js
```

### Design choices

- **LLM for language, code for booking.** The LLM reads messy Hindi/English replies into a strict schema. Who gets which technician slot is plain deterministic code, because a schedule must never be "creative" and has to be testable.
- **Offline mode.** Each LLM step has a rule-based twin that returns the same Pydantic model. Tests run offline, so results can be reproduced, and live calls keep working if the LLM is rate-limited or down.
- **Capacity.** Ramesh and Suresh work 4 slots each and Imran works mornings only (2 slots). That makes 10 cells, all 10 booked, so a slot opens only when someone cancels or moves. Skills matter: Suresh doesn't do ACs, so the AC customer at the front of the waiting list can't take a freed Suresh slot. The reason line says exactly that.
- **Policies.** No answer, wrong key twice or an opt-out never cancels a visit: the slot is held as *tentative* and a human follows up (SMS only for opt-outs). Saying "I will not be home" releases the slot (no wasted trip) and sends the customer to rebooking. A requested slot that is full keeps the current slot and notes the preference. A vague time gets one clarifying question, then a tentative slot plus a human. Safety words (burning, smoke, sparks, shock) get FAQ safety advice and an urgent handoff.

## Why each kind of data is in which database

| Data | Database | Why |
|---|---|---|
| Customers, technicians, slots, visits, waiting list, final schedule | **PostgreSQL** | Fixed structure with relationships (visit → customer, schedule → technician/slot) that must stay consistent. The key business rule, *one job per technician per slot*, is a `UNIQUE` constraint the database enforces even if the code has a bug. Transactions keep "free a slot + give it to a waiting-list customer" all or nothing. The schedule-by-technician query is a simple JOIN. |
| Call responses (each key press / no answer) | **PostgreSQL** | Small, fixed-shape, audit-type rows tied to a visit and customer by foreign keys. `UNIQUE (run_id, visit_id, attempt)` makes a retried write a no-op (idempotency). The `do_not_call` opt-out is also here because every dial must check it reliably. |
| Call transcripts, extracted JSON, RAG results, agent decision logs | **MongoDB** | Each call is one nested document whose shape varies: 2 turns or 15, a clarification or not, a RAG answer or not, a handoff or not, and the JSON schema may grow. A document store saves it as is, with no migrations, and can still query inside it (`{"handoff.required": true}`). This data is written once and read for review, analytics or fine-tuning, so it doesn't need joins or cross-table transactions. |

Demo: `python -m voice_agent.run --show-db` prints the DDL ([`sql/schema.sql`](sql/schema.sql)), runs [`sql/schedule_by_technician.sql`](sql/schedule_by_technician.sql), prints one `call_sessions` document and runs the handoff query ([`docs/mongo_queries.js`](docs/mongo_queries.js) has the same queries for `mongosh`).

## Fine-tuning data

[`data/finetune.jsonl`](data/finetune.jsonl) holds 10 chat-format examples (system / user conversation / assistant JSON) in English, Hindi and Hinglish. They cover normal details, a vague time, urgent smoke and burning smell, not home, a cost question and an opt-out. Every answer is validated against `VisitDetails` in the tests.

## What is simulated / limits

- **No real phone calls.** `channel.py` plays scripted customers (`mock_data.SCRIPTS`) or reads your keyboard. A Twilio/Exotel adapter would implement the same three methods (`menu`, `ask`, `say`). No telephony account is used and no number is dialled. The redial after no answer happens at once in the simulation (it would be ~30 min in production).
- **Simulated human team.** In batch runs the human team is a stand-in that acknowledges each handoff (`runner.simulated_human`). In `--interactive` mode you type the human decision.
- **Offline parsers.** The rule-based parsers know only this domain's keywords and don't translate Hindi problem text to English (the LLM does).
- **Checkpointer.** The checkpointer is in memory. Production would use the Postgres checkpointer so a paused handoff survives a restart.
