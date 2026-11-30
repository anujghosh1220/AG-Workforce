# CLOUDFLARE PAGES — public static frontend

This guide deploys **only the frontend** of AG WORKFORCE as a free static site
on Cloudflare Pages, in `cloud-demo` mode. The live application remains your
private local backend — see DEPLOYMENT.md.

## What gets deployed

- `frontend/` builds to static files (`dist/`) — HTML, JS, CSS, SVG assets.
- With `VITE_APP_MODE=cloud-demo` the app renders the demo page
  (`src/pages/Demo.tsx`): product documentation only, **zero API calls, zero
  live data, zero localhost/private-network requests**.
- `frontend/public/_redirects` → SPA fallback (`/* /index.html 200`).
- `frontend/public/_headers` → immutable caching for `/assets/*`, baseline
  security headers for everything else.

## One-time dashboard steps

1. Push this repository to GitHub (already done — `main` branch).
2. Cloudflare dashboard → **Workers & Pages** → **Create** → **Pages** →
   **Connect to Git**.
3. Authorise GitHub and select `anujghosh1220/AG-Workforce`.
4. Configure the project:

   | Setting | Value |
   |---|---|
   | Project name | `ag-workforce` (or any available name) |
   | Production branch | `main` |
   | Framework preset | None / Vite (auto-detected) |
   | Root directory | `frontend` |
   | Build command | `npm run build` |
   | Build output directory | `dist` |

5. **Environment variables** (Pages → Settings → Environment variables —
   add for *Production* and *Preview*):

   | Variable | Value |
   |---|---|
   | `VITE_APP_MODE` | `cloud-demo` |
   | `VITE_API_BASE_URL` | *(leave unset/empty)* |

   Do **not** set `VITE_API_BASE_URL` to `localhost`, `127.0.0.1`, or any
   private address — `VITE_*` values are bundled into public JS.

6. Save and deploy. First build takes a few minutes; subsequent pushes to
   `main` auto-deploy, other branches get preview URLs.

## Node version

Vite 8 / React 19 need Node ≥ 20.19 (22 recommended). Cloudflare Pages'
default Node is new enough; if a build ever fails on engine checks, add an
`.nvmrc` or set `NODE_VERSION=22` in the same environment-variables panel.

## Verify after deploy

- `https://<project>.pages.dev` loads the demo page with the
  "HOSTED DEMO — NO LIVE BACKEND" badge.
- Browser devtools → Network: **no requests to `/api/*`, no localhost**.
- Refresh on any path returns the app (SPA fallback works).
- `/assets/*.js` responses carry `Cache-Control: immutable`.

## What is deliberately NOT deployed

- The FastAPI backend, SQLite database, Ollama, scheduler, file outputs.
- Any secrets — none are needed; the static build contains no credentials.
- Live agent/mission/Brain data — the demo mode cannot display it.

## Future: a hosted backend

If a public live version is ever wanted, it requires (in order): real
authentication, an authenticated API host (Workers/D1/R2 or a VPS), TLS,
secret management, and a threat review — the current loopback-only model is a
security boundary, not a limitation to route around. See DEPLOYMENT.md.
