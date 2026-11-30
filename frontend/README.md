# AG WORKFORCE — frontend

React 19 + TypeScript + Vite + Tailwind CSS 4 command centre for the AG
WORKFORCE multi-agent organisation. See the repository root README,
SETUP.md, SECURITY.md and CLOUDFLARE_PAGES.md.

## Modes

- **Local (default)** — `npm run dev` on :5173 proxies `/api` to the FastAPI
  backend on :8000; `npm run build` output is served same-origin by the
  backend in production-local mode.
- **Cloud demo** — `VITE_APP_MODE=cloud-demo npm run build` produces the
  static hosted build (demo page only, no backend calls). See
  `frontend/.env.example`.

## Scripts

```bash
npm ci          # install from lockfile
npm run dev     # dev server :5173
npm run build   # tsc -b && vite build → dist/
npm run lint    # oxlint
npm run preview # preview the production build
```

## Layout

- `src/App.tsx` — view router + per-view error boundary
- `src/components/` — Shell (nav), Comms, shared UI kit (`ui.tsx`)
- `src/pages/` — Command, Network (React Flow mesh), Agents, Missions,
  Brain, Feed, Founder, Settings, Outputs, Demo
- `src/lib/api.ts` — typed API client (`VITE_API_BASE_URL` aware)
- `src/store.ts` — zustand org state + SSE stream
