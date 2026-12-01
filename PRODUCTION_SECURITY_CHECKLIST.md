# PRODUCTION SECURITY CHECKLIST — before ANY public backend exposure

The backend is **deliberately unauthenticated + loopback-only** today.
Everything below is REQUIRED before `LOCAL_ONLY_GUARD=false` + `AUTH_ENABLED=true`.

## Implemented (code, tested)
- [x] `app/core/auth.py` — PBKDF2-HMAC-SHA256 (200k iters) password hashing,
      HMAC-signed session tokens with expiry (`AUTH_SESSION_HOURS`, default 72).
- [x] `POST /api/auth/login` — returns token; 404 unless `AUTH_ENABLED=true`.
- [x] `LOCAL_ONLY_GUARD` setting — middleware bypass ONLY when explicitly false.
- [x] `ZERO_BUDGET_MODE` — metered providers hard-blocked.
- [x] CSRF guard (cross-site Origin/Sec-Fetch-Site rejection) — already active.
- [x] Loopback middleware — already active (default).
- [x] Restricted CORS (dev origins only).
- [x] Docs/OpenAPI disabled.
- [x] Output filename containment + size cap (`services/storage.py`, 2 MB).
- [x] SSRF-pinned `fetch_url` (existing).

## REQUIRED before hosted launch (manual)
- [ ] **Set founder password**: user row currently has `password_hash="!"`.
      Hash a real password: `python -c "from app.core.auth import hash_password;print(hash_password('YOUR-PW'))"`
      and update the `users` row — do this via a one-off script, not the API.
- [ ] **`AUTH_ENABLED=true` + `AUTH_TOKEN_SECRET=<256-bit random>`** in `.env`.
      The app refuses to boot in hosted auth mode without a secret ≥16 chars;
      there is NO fallback to `JWT_SECRET` (a default/placeholder secret would
      make session tokens forgeable).
- [x] **`deps.owner` enforces bearer tokens when `AUTH_ENABLED=true`** —
      implemented: `Authorization: Bearer <token>` → `verify_session_token`
      → user lookup; missing/invalid → 401. Local mode unchanged.
- [ ] **Rate-limit `/api/auth/login`** at the reverse proxy (e.g. Caddy
      `rate_limit` or nginx `limit_req`) — no app-level limiter yet.
- [ ] **TLS everywhere** — Caddy auto-HTTPS or nginx+certbot. Never HTTP.
- [ ] **Security headers on the API host** — add CSP/HSTS via proxy or
      FastAPI middleware (`X-Content-Type-Options`, `X-Frame-Options: DENY`,
      `Referrer-Policy`, HSTS when TLS confirmed).
- [ ] **CORS**: set `PUBLIC_ORIGINS=https://app.example.com` (comma-separated
      FULL origins — scheme + host + optional port; matched exactly, not by
      hostname). Dev origins remain for local dev. CSRF guard accepts the
      same normalized list.
- [ ] **Secrets hygiene**: `.env` on server only, `chmod 600`, never in repo,
      rotate `AUTH_TOKEN_SECRET`/`JWT_SECRET`/provider keys if ever exposed.
- [ ] **Audit log review**: `audit_log` table exists — schedule periodic review.
- [ ] **Backup encryption**: DB backups contain everything — encrypt at rest
      if the VM/provider isn't trusted.
- [ ] **Dependency pinning**: `requirements.txt` is unpinned — generate a lock
      (`pip freeze > requirements-lock.txt`) for reproducible deploys.
- [ ] **Fail2ban / ssh hardening** on the VM; disable password SSH auth.

## Agent permission invariants (must remain true)
- Agents never send/publish/pay — drafts only; approvals gate CONFIRMED facts.
- Untrusted external content is labelled; Brain provenance never auto-promoted.
- `submit_result`, delegation depth, task/time budgets enforced in runtime.

## Kill-switches
| Situation | Action |
|---|---|
| Suspected compromise | `LOCAL_ONLY_GUARD` stays true + stop service; rotate all secrets |
| Cost risk | `ZERO_BUDGET_MODE=true` + restart (blocks metered providers instantly) |
| Bad deploy | `git checkout <prev-sha>` + restart; DB untouched (additive schema) |
