# VERCEL DEPLOYMENT — public static frontend (demo mode)

Deploys **only the frontend** of AG WORKFORCE to Vercel as a static site, in
`cloud-demo` mode — the same demo build used for Cloudflare Pages. The live
application (FastAPI backend, SQLite, Ollama, scheduler, agent organisation)
is **not** part of this deployment and stays private on localhost.

Cloudflare Pages and Vercel are **alternative hosts for the same demo
frontend** — one repo, one build, pick either (or both).

## Project settings

| Setting | Value |
|---|---|
| Git repository | `anujghosh1220/AG-Workforce` |
| Production branch | `main` |
| Framework preset | Vite |
| Root directory | `frontend` |
| Install command | `npm ci` |
| Build command | `npm run build` |
| Output directory | `dist` |
| Node.js | 22 |
| `VITE_APP_MODE` | `cloud-demo` |
| `VITE_API_BASE_URL` | leave **unset** |

`frontend/vercel.json` provides the SPA rewrite (`/* → /index.html`) so
refreshes and deep links never 404. Static assets under `/assets/` are
content-hashed by Vite and served directly — the rewrite does not interfere.

## One-time setup

1. Go to <https://vercel.com/new> and sign in.
2. **Import Git Repository** → authorize GitHub → select
   `anujghosh1220/AG-Workforce`.
3. Vercel auto-detects Vite. Override the defaults to match the table above:
   - **Root Directory**: `frontend` — click *Edit*, set `frontend`. Vercel
     will auto-fill install/build/output; verify they match.
4. **Environment Variables** (Project → Settings → Environment Variables —
   enable for **Production** and **Preview**):

   | Name | Value |
   |---|---|
   | `VITE_APP_MODE` | `cloud-demo` |

   Do **not** set `VITE_API_BASE_URL`. `VITE_*` values are inlined into the
   public JS bundle — never put secrets or private URLs there.

5. Click **Deploy**. First build takes a few minutes.

## After the first deploy

- Every push to `main` auto-deploys to production.
- Pushes to other branches / PRs get preview deployments automatically.
- Changing env vars requires a **redeploy** (Deployments → ⋯ → Redeploy) —
  env changes do not apply retroactively.

## Verify the deployment

- Site loads the demo page with the **HOSTED DEMO — NO LIVE BACKEND** badge.
- DevTools → Network: no `/api/*` requests, no `localhost`/`127.0.0.1`,
  no `EventSource` connections.
- Visit a nested path directly and refresh — SPA rewrite serves the app.

## Troubleshooting

- **Build fails on Node version**: set Project → Settings → Node.js Version
  to `22.x`.
- **Blank page / 404 on refresh**: confirm `frontend/vercel.json` is committed
  and root directory is `frontend` (the file must sit at the served root's
  parent — Vercel reads it from the project root directory setting).
- **Demo shows the live app instead**: `VITE_APP_MODE` is missing or misspelled
  in env vars — fix and redeploy.
- **Build logs**: Project → Deployments → click the deployment → Build Logs.

## Custom domain (optional)

Project → Settings → Domains → add your domain, follow the DNS instructions
Vercel shows (usually a CNAME to `cname.vercel-dns.com`).

## What is NOT hosted here

FastAPI, SQLite, Ollama, the scheduler, mission execution, the Brain, agent
collaboration — none of it. This is a public product-demonstration frontend.
See DEPLOYMENT.md for future hosted-backend requirements (authentication
first — the current backend is loopback-only by design).
