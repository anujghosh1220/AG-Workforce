# SECURITY — AG WORKFORCE

## Model: single-owner, localhost-only

There is **no authentication** — deliberately. AG Workforce is a personal
system for exactly one founder on one machine.

- `api/deps.py::owner` resolves the single founder `User` row (auto-provisioned).
- `main.py` middleware rejects any `/api` or `/auth` request whose client is
  not loopback (`127.0.0.1`, `::1`, `localhost`, `testclient`) — even if
  uvicorn is accidentally bound to `0.0.0.0`.
- **CSRF guard** (`main.py::csrf_guard`): mutating requests (`POST/PUT/PATCH/
  DELETE`) to `/api` are rejected when `Sec-Fetch-Site: cross-site` or when
  `Origin` is present with a non-loopback host. Because the API is
  unauthenticated, any website the founder visits could otherwise fire
  "simple" cross-origin POSTs (no CORS preflight) at state-changing
  endpoints — e.g. confirming Brain records, cancelling missions, or
  disabling agents. Browsers always send these headers on such requests;
  curl and the same-origin SPA send neither and are unaffected.
- CORS allows only the Vite dev origins (`localhost:5173`, `127.0.0.1:5173`).
- Production mode serves the SPA same-origin from FastAPI — no CORS needed.
- Docs/OpenAPI are disabled (`docs_url=None`, `openapi_url=None`).

**Before any LAN access, public hosting, or multi-user use, an authentication
layer MUST be implemented** (the `users`/`password_hash` schema and
`user_id`-scoped queries already anticipate it).

## Data protection

- All tables are scoped by `user_id`; the single founder owns everything.
- API keys only in `backend/.env` (gitignored via `.gitignore`).
- `.env.example` contains placeholders only.
- `password_hash="!"` on the auto-provisioned founder row — no usable credential exists.
- SQLite runs with `journal_mode=WAL`, `synchronous=NORMAL` and
  `foreign_keys=ON` on every pooled connection (per-connection event hook).

## Agent / tool security

- Per-agent tool allow-lists enforced server-side on every call
  (`runtime.py`), independent of what the model requests.
- `brain_write` can never set `CONFIRMED` for ordinary kinds; for protected
  kinds (client/financial/decision) a CONFIRMED request is downgraded to
  REPORTED and opens a founder `Approval` — the founder's own CONFIRMED
  writes remain trusted. Every `pending_approval` record has exactly one
  resolvable approval; rejecting clears the pending flag.
- Agent `memory_kinds` restrict Brain reads AND writes in BOTH recall and
  the `brain_search`/`brain_write` tools (`kinds=[]` = no access,
  `None`/`["*"]` = unrestricted).
- `pending_approval` is sticky: non-founder writes can never clear a
  pending founder-approval state, and each `brain_confirm` Approval stores a
  content hash — approving after the record changed is refused (409), and
  approvals can only be resolved once.
- Delegation depth is computed **server-side** from the parent task —
  model-supplied depth values are ignored. Allow-lists
  (`can_delegate_to`), depth cap, mission task cap (25), duplicate-task
  detection, per-tool-call loop detection (2 identical calls), **max 8 tool
  calls per step**, 120s per-tool timeout, step cap, shared per-task time
  budget, per-task/per-mission token budgets, global concurrent-task
  semaphore, collaboration caps (5 participants / 3 rounds / 10 per task /
  30 per mission).
- Tasks/messages/brain writes submitted by orphaned workers after
  cancel/timeout/finalization are rejected (mission/task status checks).
- Mission retry is single-flight (in-memory guard + per-mission scheduler
  lock); cancel state is cleared only when a retry actually proceeds.
- Inter-agent and fetched-web content is injected as explicitly UNTRUSTED
  data — prompt-injection defence by framing, not by filtering.
- `calculate` is an AST whitelist evaluator (no `eval`); exponentiation
  requires a literal exponent ≤ 1000 and results are magnitude-capped.
- `fetch_url` SSRF protection: hostname resolved once, **every** resolved IP
  must be global (loopback/private/link-local/reserved rejected, incl.
  non-canonical IP forms), the connection is **pinned to the validated IP**
  (DNS-rebinding safe) with correct `Host` header and TLS SNI, redirects are
  re-validated per hop, URLs with embedded credentials are rejected, bodies
  are streamed with a hard byte cap.
- `csv_parse` caps input (500KB), columns (100), stats rows (5000) and
  sample cell size; `save_output`/`read_file` sanitize filenames (no path
  traversal, symlink containment check, format allowlist).
- Settings keys/values are validated; Pydantic bounds on all agent/misson
  inputs; `limit` params clamped (SQLite `LIMIT -1` = unlimited otherwise).
- Every tool call, message, brain write, mission and approval is audit-logged.

## Known limitations (honest)

- Loopback check trusts `request.client.host` — a reverse proxy on the same
  machine could spoof it; **do not proxy or tunnel this app** without adding
  authentication at the proxy.
- CSRF guard relies on browsers sending `Origin`/`Sec-Fetch-Site`; a
  same-machine malicious process can still hit the API directly (it already
  could — the API is intentionally unauthenticated). Any loopback origin is
  trusted regardless of port — a hostile page served by *another* local dev
  server could still POST; acceptable only because every local process is
  already inside the trust boundary.
- `/api/system/restore` refuses to run while missions are active and pins
  confirmation to the exact backup filename; it still cannot stop a
  determined same-machine process — treat backups as founder-only tooling.
- SQLite file permissions rely on OS defaults; keep the directory private.
- No rate limiting (single user, local only).
- No encryption at rest.
