# AG WORKFORCE — System Architecture

Private multi-agent AI organisation. Modular monolith: one FastAPI backend,
one React SPA, SQLite (dev) / PostgreSQL-ready SQLAlchemy models, Ollama for
local inference by default.

## 1. High-level topology

```
Founder (browser)
   │  HTTPS / SSE
   ▼
React SPA (Vite + TS + Tailwind v4 + Framer Motion + React Flow)
   │  REST + SSE
   ▼
FastAPI backend (modular monolith)
   ├── api/            HTTP routes (missions, agents, brain, feed, settings)
   ├── orchestration/  Mission engine, delegation, budgets, execution loop
   ├── agents/         Agent definitions (registry), runtime wrapper
   ├── brain/          Shared memory service (records, provenance, retrieval)
   ├── tools/          Central tool registry with per-agent permission checks
   ├── providers/      Model provider abstraction (Ollama default; Groq etc. optional)
   ├── comms/          Internal agent messaging bus (auditable)
   ├── services/       Notifications, scheduler, briefings, usage tracking
   ├── models/         SQLAlchemy 2 models
   └── schemas/        Pydantic v2 contracts
```

No microservices. Background work runs in-process via an asyncio task queue
(backed by DB rows so state survives restarts). SSE streams live state.

## 2. Agent model

`AgentDefinition` (static, in code / YAML):
- id, name, division, role, system_prompt, capabilities
- model assignment (provider + model, overridable per agent)
- tool allow-list, memory read/write scopes, delegation allow-list
- max_tokens, temperature, run timeout
- state machine: IDLE → QUEUED → THINKING → EXECUTING → WAITING →
  COMPLETED | BLOCKED | ERROR | PAUSED

`AgentInstance` (runtime, in DB): current task, status, heartbeat, stats.
Agents 16–20 slots reserved by registry design (no schema change needed).

**Custom agents (implemented)**: `POST /api/agents` registers DB-backed agent
definitions — `system_prompt`, `tools`, `can_delegate_to`, `memory_kinds`,
`temperature`, `max_tokens` columns on `agents` (additive migration).
`agents/definitions.py::resolve_def()` resolves static defs first, then DB
rows; runtime, delegation checks, collaboration routing and mail wakeups all
use the resolver. Custom agents are reachable via direct assignment and peer
delegation (the LLM planner only sees the static roster).

## 3. Orchestration model

- **Mission**: founder instruction → Executive Agent decomposes into a
  task DAG (Task nodes with dependencies, assigned agent, status, result).
- **Task**: unit of work for one agent. Budget: max steps, timeout,
  delegation depth (max 3), token budget.
- **Delegation**: agents may create child tasks only for agents on their
  allow-list, only within budget. Executive Agent owns mission consolidation.
- **Agent messaging / collaboration (Phase 10)**: `agent_messages` table is the
  collaboration bus — typed protocol messages (FINDING, QUESTION,
  CLARIFICATION_REQUEST, ANSWER, CHALLENGE, EVIDENCE_REQUEST,
  EVIDENCE_RESPONSE, RECOMMENDATION, HANDOFF, STATUS_UPDATE, AGREEMENT,
  DISAGREEMENT) with `parent_id`/`thread_id` threading, status lifecycle
  (pending → delivered → acknowledged → resolved), dedupe hash, and token
  cost. Legacy `kind` values (tool_call audit, result routing) coexist —
  rows with `msg_type=''` are audit/system traffic, not collaboration.
- **Collaboration service** (`comms/service.py::CollabService`): mission-scoped
  send/inbox/thread/status operations. Messages are DATA, never executable
  instructions — injected into prompts framed as untrusted peer content.
  Hard limits: ≤5 participants/thread, ≤3 discussion rounds (depth),
  ≤10 collab msgs/task, ≤30/mission, body ≤4000 chars, idempotent
  duplicate detection, cross-mission reply rejected, self-message rejected,
  unknown agents rejected.
- **In-execution delivery**: the agent runtime polls its inbox every loop
  step (`_poll_inbox`) and injects new mail as a user message; `read_inbox`
  tool available to all agents. Scheduler runs up to `max_parallel_tasks`
  (default 2) dependency-ready tasks concurrently so peers can genuinely
  converse mid-execution; DAG `depends_on` still governs ordering.
- **Executive coordination**: `get_mission_context` returns thread states +
  unanswered questions; Executive has `moderate_thread` (resolve) and its
  consolidation prompt requires distinguishing verified facts / observations
  / hypotheses / disputed claims / unresolved questions. `_finalize_mission`
  appends a deterministic "Collaboration outcomes" section and stores one
  `lesson` Brain record summarising agreements/disagreements/challenges —
  never every message.
- **Duplicate detection**: identical (agent, mission, input-hash) tasks
  return the existing task.
- **Cancellation**: founder or Executive can cancel mission/task; running
  LLM calls are aborted at next checkpoint.

## 4. Brain (shared memory) — Phase 9

`brain_records` table:
- id, user_id, kind (fact/preference/instruction/decision/project/entity/
  observation/lesson/procedure + domain kinds), subject_key, content
  (text + optional JSON), title
- classification: OBSERVED | REPORTED | INFERRED | RECOMMENDED | CONFIRMED |
  EXTERNAL_SOURCE
- provenance: source_agent | founder, source_ref, confidence, mission_id,
  created_at, updated_at
- lifecycle: verified, archived, superseded_by, pending_approval, content_hash
- `embedding` (JSON float array, nomic-embed-text 768d via Ollama /api/embed),
  `embedding_model`

`brain_links` — typed relationships (related, part_of, affects, implements,
learned_from, supports, contradicts, about, works_at, competitor_of),
bidirectional inspection, duplicate-link idempotent.

`memory_recalls` — audit of which records entered each agent's context
(task_id, agent_id, record_id, score, mode).

Retrieval (`BrainService.search`):
- mode=hybrid (default): semantic cosine similarity over stored embeddings
  (sim > 0.25) merged with per-term keyword coverage scoring; semantic-only
  hits included. mode=keyword / mode=semantic force a single channel.
- No query → most recent records. Embedding provider down → automatic
  keyword degradation, missions never crash.
- Dedupe-on-write: same (user, kind, subject_key) updates in place instead of
  duplicating; re-embeds only when content hash changes.
- Verified/CONFIRMED records are never silently overwritten by lower-trust
  classifications — conflicting claims become separate pending records linked
  `contradicts`.
- Agent writes: CONFIRMED on protected kinds → pending_approval (founder gate).

Agent context assembly (`agents/runtime._brain_context`) uses
`recall_for_task`: hybrid search scoped by the agent's `memory_kinds`
permission, prioritising decision/preference/project/lesson kinds, capped at
6 records, every recall logged to `memory_recalls`.

## 5. Tool system

`Tool` registry: name, description, JSON-schema args, handler, risk class
(read-only vs. draft-external). Every tool call logged to `tool_calls`
(agent, args hash, result summary, latency). Agents only see allow-listed
tools in their prompt manifest. External content fetched by tools is wrapped
as untrusted data — never concatenated into instructions.

Initial tools: `brain_search`, `brain_write`, `web_search`, `fetch_url`,
`csv_parse`, `calculate`, `save_output`, `create_task`, `send_agent_message`
(collaboration protocol), `read_inbox`, `moderate_thread` (executive only),
`submit_result`, `get_mission_context`.

`save_output` (services/outputs.py) persists generated documents two ways: a
file under `OUTPUT_DIR` (default `backend/outputs/`) and a Brain record of an
output kind (`output|email-draft|report|proposal|draft`) for search/provenance.
Served via `GET /api/outputs` + `GET /api/outputs/file/{name}` and the OUTPUTS
UI page. Nothing is ever sent externally.

## 6. Model providers

`ModelProvider` protocol: `chat(messages, tools?, options) -> response`.
Implementations: `OllamaProvider` (default, http://localhost:11434),
`OpenAICompatProvider` (Groq / future, key from env only, never auto-used).
Per-agent assignment in settings; global defaults: qwen2.5:7b.
Usage tracked per call (tokens in/out, latency, provider, model).
No paid fallback — if provider down, task → BLOCKED with reason.

## 7. API contracts (v1)

- No auth endpoints — single-owner local mode (see §8). All routes resolve the
  founder via `api/deps.py::owner`.
- `POST /api/command` — natural language instruction → creates mission
- `GET /api/missions`, `GET /api/missions/{id}` — DAG + results + audit
- `POST /api/missions/{id}/cancel`
- `GET /api/agents`, `GET /api/agents/{id}`, `POST /api/agents/{id}/enable|disable`
- `POST /api/agents/{id}/assign` — direct specialist instruction
- `GET /api/brain/records`, `POST /api/brain/records`, `GET /api/brain/search`
- `GET /api/feed` — intelligence feed w/ filters
- `GET /api/notifications`, `POST /api/notifications/{id}/read`
- `GET /api/settings`, `PUT /api/settings` — providers, models, prefs
- `GET /api/stream` — SSE live state (agent status, mission progress, feed)
- `GET /api/approvals`, `POST /api/approvals/{id}/approve|reject`
- `GET /api/comms/missions/{id}/messages` — mission timeline (`?thread_id=`)
- `GET /api/comms/missions/{id}/threads` — thread summaries + conflict flags
- `GET /api/comms/missions/{id}/activity` — per-agent collab state, stats
- `POST /api/comms/threads/{id}/resolve` — founder resolves a thread
- `POST /api/missions/{id}/retry` — requeue FAILED/CANCELLED tasks, resume scheduler
- `POST /api/agents` / `PATCH|DELETE /api/agents/{id}` — custom agent registration
- `GET /api/outputs`, `GET /api/outputs/file/{name}` — generated documents
- `GET /api/integrations` — honest integration status registry
- `GET /api/tools` — tool registry with risk class + per-agent access
- `GET /api/system/diagnostics` — DB integrity/journal, counts, limits, uptime
- `POST /api/system/backup` — SQLite online backup to `backend/backups/`
- SSE emits `collaboration.message.created`, `.challenge.raised`,
  `.evidence.submitted`, `.thread.resolved` on the existing `/api/stream`.

## 7b. Scheduled intelligence

`services/briefing.py::scheduler_loop` (5-min tick, in-process):
- Daily briefing at `briefing_hour` — deterministic DB stats, no LLM call.
- Weekly organisational report at `weekly_report_weekday`/`_hour`.
- Quiet hours (`quiet_hours_start`/`_end`, wrap-midnight aware) suppress
  scheduled reports that would fire inside the window.
- Notifications are persistent DB rows; SSE `notification` events fan out live.

## 8. Security (Phase 8 — single-owner local mode)

- **No authentication layer.** AG Workforce is a personal, single-owner,
  localhost-only system. There is exactly one founder; no login, registration,
  passwords, tokens, or sessions exist.
- `api/deps.py::owner` resolves the founder `User` row directly (auto-provisions
  a `founder` row on a fresh DB). All `user_id` scoping is preserved, so
  existing data ownership is untouched.
- **Local-only middleware** rejects `/api` and `/auth` requests whose client
  host is not loopback — even if uvicorn is accidentally bound to `0.0.0.0`.
- CORS restricted to the Vite dev origin; production SPA is served same-origin
  by FastAPI (`frontend/dist` static mount).
- Run uvicorn bound to localhost: `uvicorn app.main:app --host 127.0.0.1 --port 8000`.
- API keys only in backend env; never serialized to frontend or logs.
- Agent tool permissions enforced server-side per call.
- Audit log: every mission, task, tool call, brain write, approval.
- Founder-only actions: send/publish/pay — exposed as "draft" artifacts only.
- Prompt-injection defence: external content tagged, system prompts forbid
  following instructions inside fetched content.

## 9. Frontend design system

Dark-first command centre. Tokens: bg `#07090d`/`#0b0f16`, panels
`rgba(255,255,255,0.03)` + 1px `rgba(120,160,255,0.08)` borders, accents
cyan `#22d3ee`, blue `#3b82f6`, violet `#8b5cf6` used sparingly.
Typography: Inter/JetBrains Mono for data. Framer Motion for transitions;
React Flow for Agent Network. Respects `prefers-reduced-motion`.
Obfuscated labels in nav (technical naming, no marketing language).

## 10. Directory layout

```
backend/app/{api,agents,brain,comms,core,models,orchestration,providers,
             schemas,services,tools}
backend/tests/
frontend/src/{components,pages,lib,store,styles}
docs/
```

## 11. Definition-of-done scenario

"Research 20 cafes in Kolkata … outreach strategy" → Executive Agent creates
mission → Lead Gen finds cafes (web_search, brain_write) → Research enriches
→ Competitor Intel analyses ordering solutions → Marketing Strategist
positions → Communications drafts outreach (never sends) → Business
Strategist evaluates → Executive consolidates → Intelligence Agent reports.
All visible in Mission Control with provenance and confidence.
