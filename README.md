# AG WORKFORCE

Private multi-agent AI organisation — a command centre where 15 specialised AI
agents plan, research, analyse, draft and report to one human founder.
Local-first: everything runs on your machine; Ollama provides inference.

## Stack

- **Backend**: Python · FastAPI · SQLAlchemy 2 (async) · Pydantic v2 · SQLite (WAL) / Postgres-ready
- **Frontend**: React 19 · TypeScript · Vite · Tailwind CSS v4 · Framer Motion · React Flow · Zustand
- **Inference**: Ollama (`qwen2.5:7b` default, `qwen2.5:3b` for lightweight agents) — optional Groq/Tavily, backend-only keys, no auto paid fallback

## Run it

Single-owner local mode — no login. See **SETUP.md** for full instructions.

```bash
# 1. Backend  (requires Ollama running: `ollama serve`)
cd backend
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt   # Windows
# .venv/bin/pip install -r requirements.txt                              # *nix
cp .env.example .env
.venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 2. Frontend (dev)
cd frontend && npm install && npm run dev      # http://localhost:5173

# Or production single-process: `npm run build` in frontend/, then just run
# the backend — it serves the SPA at http://localhost:8000
```

## Security model

Localhost-only personal system — no accounts or passwords. A middleware rejects
non-loopback API clients, CORS is restricted to the dev origin, API keys stay
in `.env`, docs/OpenAPI are disabled. **Authentication is required before any
LAN/public/multi-user deployment** — see SECURITY.md.

## Architecture

See `docs/ARCHITECTURE.md`, `AGENTS.md`, `INTEGRATIONS.md`, `SECURITY.md`,
`TESTING.md`, `DEPLOYMENT.md`. Highlights:

- `app/orchestration/engine.py` — mission lifecycle: plan → schedule → consolidate (+ safe retry)
- `app/orchestration/planner.py` — Executive Agent turns instructions into task DAGs
- `app/agents/` — 15 agent definitions + DB-registered custom agents (slots 16+) + tool-use runtime
- `app/brain/` — shared provenance-tracked memory, hybrid semantic+keyword retrieval
- `app/tools/` — permissioned registry: brain_*, web_search (DDG/Wikipedia/Tavily), fetch_url, csv_parse, calculate, save_output, create_task, send_agent_message, read_inbox, moderate_thread, submit_result, get_mission_context
- `app/services/outputs.py` — generated documents/reports store (files + Brain records)
- `app/comms/` — 12-type threaded agent collaboration protocol with hard limits
- `app/providers/` — Ollama default; optional Groq (key required, never auto-used)
- `app/api/` — REST + SSE (`/api/stream`), integrations registry, diagnostics, backup

## Guarantees

- Agents never send/publish/pay — all external material is a founder-reviewed draft.
- CONFIRMED business facts require founder approval.
- Delegation depth, task budgets, duplicate detection, timeouts, cancellation, retry.
- Every tool call, message and brain write is audited.

## Tests

```bash
cd backend && .venv/Scripts/python -m pytest tests -q   # 50 tests
cd frontend && npm run build && npm run lint
```

CI (`.github/workflows/ci.yml`) runs the backend suite and the frontend
typecheck/lint/build on every push and pull request — no API keys or Ollama
required.

## Two deployment modes — read this first

AG WORKFORCE ships in two deliberately separate modes:

| Mode | What it is | Backend? |
|---|---|---|
| **Local founder mode** (default) | The complete private application — live agents, missions, Brain, approvals, outputs | FastAPI + SQLite + Ollama on `127.0.0.1:8000` |
| **Cloud demo mode** (`VITE_APP_MODE=cloud-demo`) | The same frontend source built as a static site (e.g. Cloudflare Pages). Renders a polished demo page with **no live data and no backend calls** — nothing is fabricated. | None — static files only |

The public static build must never reach your local backend: the demo build
makes zero `/api` requests and never references `localhost`/`127.0.0.1`.
Switching modes is a build-time env var — see `frontend/.env.example`.

## Cloudflare Pages (public frontend)

The `frontend/` directory is a standalone Vite app, ready for free Cloudflare
Pages hosting. Exact dashboard steps: **CLOUDFLARE_PAGES.md**.

- Framework preset: none required (Vite auto-detected)
- Root directory: `frontend` · Build command: `npm run build` · Output: `dist`
- Set env var `VITE_APP_MODE=cloud-demo` in Pages → project → Settings →
  Environment variables (production + preview).
- `frontend/public/_redirects` provides the SPA fallback; `_headers` sets
  immutable caching for hashed assets and baseline security headers.

**The backend is NOT part of the Pages deployment.** The live system remains
your private localhost application. See DEPLOYMENT.md for future hosted-backend
options.

## Repository

```
backend/    FastAPI app — agents, orchestration, brain, comms, tools, api, tests
frontend/   React 19 SPA — command deck, mesh, missions, cortex, signals, …
docs/       ARCHITECTURE.md
*.md        SETUP · DEPLOYMENT · SECURITY · TESTING · INTEGRATIONS · AGENTS
            CLOUDFLARE_PAGES · CONTRIBUTING
```

Local data (`*.db`, `backups/`, `outputs/`, logs, `.env`) is git-ignored and
never committed — see `.gitignore` and SECURITY.md.
