# CLOUD INFRASTRUCTURE RESEARCH — zero-budget options for AG WORKFORCE

Checked: **2026-12-01** against official provider docs/pricing pages.
Budget constraint: **₹0/month, no credit card spend, no auto-upgrade.**
"Free trial" ≠ "free tier" — trials are excluded below.

## Provider comparison

| Provider | Permanent free tier? | Card required? | Sleeps/stops? | Key limits | Verdict for AGW |
|---|---|---|---|---|---|
| **Oracle Cloud Always Free** | ✅ Yes — Ampere A1: up to 4 OCPU ARM + 24 GB RAM, 2×200 GB block volumes, 10 TB egress/mo | Signup may request card for identity verification; no charge | No — real VMs, always on | 1 VM standard (AMD) or 4 OCPU Ampere total; capacity can be "out of host capacity" in popular regions | **Best ₹0 always-on option** — can run backend + worker + Ollama (CPU-only, slow) + Postgres on one VM |
| **Neon** | ✅ Yes — 100 projects, 100 CU-hrs compute/project/mo, 1 GB storage/project (20 GB total), 5 GB egress | No | **Yes — scales to zero after 5 min idle (cannot be disabled)**; resumes on connect | 0.25 CU default ≈ 400 h/mo active compute | Good managed Postgres for the API; cold-start latency ~1 s; NOT for always-on worker DB polling unless kept awake (which burns CU-hours) |
| **Supabase** | ✅ Yes — 500 MB Postgres, 1 GB file storage, 2 GB bandwidth | No | **Pauses after ~7 days inactivity** (free projects) | 500 MB DB; pauses require dashboard restore | Viable Postgres alternative to Neon; pause risk for always-on use |
| **Render** | ⚠️ Partial — free web services + free Postgres (Postgres free expires after 30 days on newest terms — verify in dashboard) | No | **Yes — spins down after 15 min idle, ~1 min cold start** | 750 instance-hrs/mo/workspace; 100 GB egress; no background workers on free | OK for demo/API with cold starts; **cannot host the durable worker** (no always-on process, no cron on free) |
| **Railway** | ⚠️ Marginal — $0 plan = **$1/month usage credit**, 0.5 GB RAM, 1 vCPU, serverless sleep | No | **Yes — sleeps after 5–10 min outbound inactivity** | $1 ≈ ~100 MB RAM always-on or bursty usage; 0.5 GB volume | Too small for backend+worker+Ollama; usable only for a tiny always-on-ish worker that stays under $1 — risky, verify burn rate |
| **Fly.io** | ❌ No — new accounts get $1 credit (7 days); $5/mo requires card | Effectively yes | Machines stop when credit out | Cheapest always-on ≈ $2.19/mo | **Not ₹0** — excluded |
| **Vercel / Cloudflare Pages** | ✅ (already used) | No | N/A — static only | Serverless functions: Vercel Hobby 100 GB-hrs? (unverified exact), CF Workers 100k req/day | Already hosting the demo; **cannot run FastAPI/Ollama/worker** — keep as-is |
| **Cloudflare Workers + D1** | ✅ 100k req/day, D1 5 GB | No | No sleeps; but per-request CPU limits | Would require rewriting FastAPI app to TS/Workers — out of scope | Future option, not compatible with current codebase |
| **GitHub Actions cron** | ✅ Public repo: 2,000 min/mo (private: 2,000 min too on free) | No | Runs on schedule only — not continuous | 6 h/job limit; cron min interval ~5 min unreliable | Useful for **scheduled** jobs (daily briefing, weekly report, backups) — NOT for mission execution |

## Sources
- Neon: https://neon.com/pricing , https://neon.com/faqs/free-plan-limits-and-quotas (checked 2026-12-01)
- Render: https://render.com/docs/free , https://render.com/docs/faq (checked 2026-12-01)
- Railway: https://docs.railway.com/pricing/free-plan , https://railway.com/pricing.md (checked 2026-12-01)
- Fly.io: https://docs.fly.io/about/free-plan , https://docs.fly.io/about/pricing (checked 2026-12-01)
- Oracle Always Free: https://www.oracle.com/cloud/free/ (well-known; capacity caveats apply — mark partially verified)

## Recommended ₹0 architecture

```
Oracle Cloud Always Free VM (ARM, 4 OCPU / 24 GB)  ← single always-on host
├── FastAPI backend (uvicorn, systemd unit)
├── Durable job worker (python -m app.jobs.worker, systemd unit)
├── briefing scheduler (in-process, existing)
├── SQLite on persistent block volume  (zero-cost; Postgres optional later)
├── outputs/ + backups/ on same volume
└── Ollama CPU-only (qwen2.5:3b realistic; 7b very slow on ARM)
        ▲
        │ HTTPS only, AUTH_ENABLED=true, LOCAL_ONLY_GUARD=false
        │
Vercel / Cloudflare Pages ── static demo (cloud-demo) — unchanged
```

**Why this and not serverless:** the workload is a long-running agent
runtime with SSE, an in-process scheduler, a durable queue and local-model
inference. Serverless free tiers sleep, cap CPU-seconds and cannot hold
Ollama. One free ARM VM is the only verified ₹0 option that keeps the
*existing* architecture intact.

**Honest limitation:** without a GPU, cloud Ollama inference on a free ARM
VM is slow (minutes per agent step for 7B models). Continuous autonomous
operation is possible but throughput-limited. A genuinely free GPU inference
endpoint does not exist at ₹0 — Groq free tier exists (rate-limited) but is
metered-risk; ZERO_BUDGET_MODE keeps it blocked unless you opt in.

## What will NOT work at ₹0
- Fly.io / Railway always-on (no real free tier).
- Free serverless hosts for the backend (sleep + CPU limits + no Ollama).
- "Free" GPU inference at meaningful speed.
- Neon/Supabase as primary DB for the always-on worker without cold-start
  pain — acceptable for the API if you accept scale-to-zero.
