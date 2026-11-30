# Contributing — AG WORKFORCE

Thanks for interest. AG WORKFORCE is a local-first, single-founder application;
contributions should preserve its security model and data guarantees.

## Ground rules

- **Never commit secrets or local data.** `.env`, `*.db`, `backups/`,
  `outputs/`, logs and `node_modules/` are git-ignored — keep it that way.
  `VITE_*` frontend variables are public; backend keys live only in `.env`.
- **No fabricated activity.** The UI must reflect real backend state — no
  fake agents, missions, stats or events.
- **Preserve the security model.** Loopback-only API, CSRF guard, no auth
  bypasses, Markdown sanitiser intact, Brain provenance enforced.
- **Real work only.** Agents never send/publish/pay; drafts stay drafts.

## Development setup

See SETUP.md. Short version:

```bash
cd backend  && python -m venv .venv && .venv/Scripts/pip install -r requirements.txt
            && .venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
cd frontend && npm ci && npm run dev        # :5173, proxies /api → :8000
```

## Before opening a PR

```bash
cd backend  && .venv/Scripts/python -m pytest tests -q   # all tests pass
cd frontend && npx tsc -b && npm run lint && npm run build
```

CI runs the same checks on every PR — see `.github/workflows/ci.yml`.
Tests must not require Ollama, API keys or network access (conftest.py
already isolates the DB and disables embeddings).

## Conventions

- Backend: async FastAPI + SQLAlchemy 2, Pydantic v2 schemas, additive-only
  migrations in `app/core/migrations.py`.
- Frontend: React 19 + TypeScript strict, shared primitives in
  `src/components/ui.tsx`, API client in `src/lib/api.ts`, state in
  `src/store.ts` (zustand). Match existing style; no new deps without reason.
- Commits: clear messages focused on *why*; keep changes reviewable.

## Deployment notes

The public Cloudflare Pages build is frontend-only demo mode
(`VITE_APP_MODE=cloud-demo`). Do not add backend URLs, secrets or live-data
paths to frontend code — see CLOUDFLARE_PAGES.md and SECURITY.md.
