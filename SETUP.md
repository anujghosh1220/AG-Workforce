# SETUP — AG WORKFORCE

Local-first multi-agent AI organisation. Everything runs on your machine;
the only external dependency is Ollama for model inference.

## Prerequisites

- Python 3.11+ (developed on 3.14)
- Node.js 20+
- [Ollama](https://ollama.com) installed and running (`ollama serve`)

## 1. Models

```bash
ollama pull qwen2.5:7b        # primary model for most agents
ollama pull qwen2.5:3b        # lightweight agents (intelligence, ops)
ollama pull nomic-embed-text  # semantic Brain memory (optional but recommended)
```

## 2. Backend

```bash
cd backend
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt   # Windows
# .venv/bin/pip install -r requirements.txt     # macOS/Linux
cp .env.example .env                            # edit only if needed
.venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The backend binds to `127.0.0.1` only. On startup it:

- creates SQLite tables (`create_all`) + additive migrations (WAL mode)
- upserts the 15 static agent definitions into `agents`
- marks missions orphaned by a previous shutdown as FAILED
- starts the briefing/report scheduler and the SSE event bus

API surface: `http://localhost:8000/api/...` — health check at `/api/health`.
If `frontend/dist` exists, the SPA is also served at `http://localhost:8000`.

## 3. Frontend (dev mode)

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173 (proxies /api to :8000)
```

Production single-process mode:

```bash
cd frontend && npm run build   # outputs dist/
# then just run the backend — it serves the SPA at http://localhost:8000
```

## 4. Verify

- `GET /api/health` → `{"status":"ok"}`
- `GET /api/agents` → 15 agents
- `GET /api/integrations` → honest status of every integration
- `GET /api/system/diagnostics` → DB integrity, counts, limits
- Open the UI → COMMAND → issue a directive.

## Database

- Default: `backend/agworkforce.db` (SQLite, WAL, busy-timeout 120s).
- Migrations are additive-only (`app/core/migrations.py`) — existing data is preserved.
- Backups: `POST /api/system/backup` or copy `agworkforce.db*` while the app runs
  (WAL is checkpointed by the endpoint). See docs/DEPLOYMENT.md.
- PostgreSQL: set `DATABASE_URL=postgresql+asyncpg://user:pass@host/db`
  (requires `asyncpg` in requirements — not installed by default).

## Optional integrations

| Integration | Env var | Effect |
|---|---|---|
| Tavily search | `TAVILY_API_KEY` | `web_search` prefers Tavily; DDG/Wikipedia remain fallback |
| Groq | `GROQ_API_KEY` | optional cloud provider — assign per-agent model_provider |
| Embeddings | `EMBEDDING_ENABLED=false` | disables semantic memory (keyword search still works) |

See docs/INTEGRATIONS.md for details.
