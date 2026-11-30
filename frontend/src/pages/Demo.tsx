import { Badge, Panel } from "../components/ui";

/**
 * Cloud-hosted demo mode (VITE_APP_MODE=cloud-demo).
 *
 * This is a STATIC deployment — there is no backend, no database, no Ollama.
 * We deliberately render NO operational data here: no agents "working", no
 * missions, no Brain records. Anything shown is product documentation only.
 * The live command centre is the local founder application — see README.
 */

const DIVISIONS: [string, string[]][] = [
  ["EXECUTIVE", ["Executive Agent — Chief of Staff: plans missions, delegates, moderates, consolidates reports"]],
  ["RESEARCH & INTEL", ["Research, Intelligence & Reporting, Growth/SEO, Competitor Intel, Opportunity Scout, Lead Gen"]],
  ["COMMS & SALES", ["Communications, Sales Strategist, Marketing Strategist, Content & Creative"]],
  ["BUSINESS & OPS", ["Business Strategist, Financial Analyst, Operations Manager"]],
  ["TECHNICAL", ["Technology — architecture, implementation plans, technical risk"]],
];

const CAPABILITIES = [
  ["Executive orchestration", "A Chief-of-Staff agent decomposes directives into tasks, delegates to specialists and consolidates verified findings."],
  ["15 specialist agents + custom units", "Research, marketing, sales, finance, operations and engineering roles — plus runtime-registered custom agents."],
  ["Agent collaboration", "Threaded agent-to-agent mail with evidence requests, challenges and bounded discussion rounds."],
  ["Shared Brain", "Persistent organisational memory with provenance (OBSERVED / REPORTED / INFERRED / RECOMMENDED / CONFIRMED) and semantic recall."],
  ["Mission management", "Dependency-aware task graphs, retries, budgets, approvals and audit-grade reports."],
  ["Local AI via Ollama", "Runs entirely on your machine — no data leaves localhost unless you configure optional providers."],
];

const STACK = [
  ["Frontend", "React 19 · TypeScript · Vite · Tailwind CSS 4 · React Flow · Framer Motion · Zustand"],
  ["Backend", "FastAPI · SQLAlchemy · SQLite · asyncio scheduler"],
  ["AI", "Ollama (local) · optional Groq / OpenAI-compatible · optional Tavily research · local embeddings"],
  ["This deployment", "Static files on a public host (Cloudflare Pages / Vercel) — frontend only"],
];

export default function Demo() {
  return (
    <div className="min-h-dvh relative">
      <div className="absolute inset-0 ambient-glow pointer-events-none" />
      <div className="relative max-w-[1100px] mx-auto px-6 py-14 space-y-8">
        {/* Header */}
        <header className="flex items-start justify-between gap-6 flex-wrap">
          <div>
            <div className="font-mono text-[10px] tracking-[0.32em] text-accent/70">AG//WORKFORCE</div>
            <h1 className="text-3xl font-semibold text-ink tracking-tight mt-2">Living AI Organisation</h1>
            <p className="text-[13px] text-dim mt-2 max-w-[560px]">
              A private, local-first command centre where an executive agent orchestrates
              specialist AI units through real missions, collaboration and shared memory.
            </p>
          </div>
          <Badge tone="warn">HOSTED DEMO — NO LIVE BACKEND</Badge>
        </header>

        {/* Mode explanation */}
        <Panel title="About this deployment">
          <div className="space-y-3 text-[12.5px] text-dim leading-relaxed">
            <p>
              You are viewing the <span className="text-ink">public static build</span> of AG WORKFORCE,
              hosted on a static site (e.g. Cloudflare Pages or Vercel). It contains the complete interface source but is
              intentionally <span className="text-ink">not connected to a backend</span> — the real
              application is a local-first system that requires its own FastAPI backend, SQLite
              database and local Ollama models running on the founder's machine.
            </p>
            <p>
              To protect the founder's data and the loopback-only security model, this public
              deployment shows <span className="text-ink">no live operational data</span>: no agent
              activity, missions, messages or Brain records are displayed here, and none are
              fabricated. Everything on this page is product documentation.
            </p>
          </div>
        </Panel>

        {/* Capabilities */}
        <Panel title="What the full application does">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {CAPABILITIES.map(([t, d]) => (
              <div key={t} className="glass rounded-lg p-4">
                <div className="text-[12.5px] font-semibold text-ink">{t}</div>
                <div className="text-[11.5px] text-dim mt-1 leading-relaxed">{d}</div>
              </div>
            ))}
          </div>
        </Panel>

        {/* Agent roster — static documentation */}
        <Panel title="The organisation — 15 core specialists">
          <div className="space-y-4">
            {DIVISIONS.map(([div, roles]) => (
              <div key={div}>
                <div className="text-[10px] font-mono tracking-[0.18em] text-accent/80 mb-1.5">{div}</div>
                <ul className="space-y-1">
                  {roles.map(r => (
                    <li key={r} className="text-[12px] text-dim flex gap-2">
                      <span className="text-faint">·</span>{r}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
            <p className="text-[10.5px] font-mono text-faint pt-1">
              Custom agents can be registered at runtime — the roster grows without schema changes.
            </p>
          </div>
        </Panel>

        {/* Stack */}
        <Panel title="Technology stack">
          <div className="space-y-2">
            {STACK.map(([k, v]) => (
              <div key={k} className="flex gap-4 text-[12px]">
                <span className="font-mono text-[10px] tracking-wider text-faint w-28 shrink-0 pt-0.5">{k.toUpperCase()}</span>
                <span className="text-dim">{v}</span>
              </div>
            ))}
          </div>
        </Panel>

        {/* Run it yourself */}
        <Panel title="Run the real application locally">
          <div className="space-y-3 text-[12.5px] text-dim">
            <p>
              AG WORKFORCE is free and runs entirely on your machine. You need Python 3.12+,
              Node.js 20+, and <a className="text-accent hover:underline" href="https://ollama.com" target="_blank" rel="noreferrer">Ollama</a>{" "}
              with a model such as <code className="font-mono text-[11px] text-ink">qwen2.5:7b</code>.
            </p>
            <pre className="glass rounded-lg p-4 font-mono text-[11px] leading-relaxed text-inkdim overflow-x-auto">{`# backend (serves API + built frontend on http://127.0.0.1:8000)
cd backend
python -m venv .venv && .venv\\Scripts\\pip install -r requirements.txt
copy .env.example .env        # then edit if you use optional providers
.venv\\Scripts\\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# frontend dev server (optional — proxies /api to :8000)
cd frontend
npm ci && npm run dev         # http://localhost:5173`}</pre>
            <p>
              Source, documentation and tests:{" "}
              <a className="text-accent hover:underline font-mono text-[11.5px]"
                href="https://github.com/anujghosh1220/AG-Workforce" target="_blank" rel="noreferrer">
                github.com/anujghosh1220/AG-Workforce
              </a>
            </p>
          </div>
        </Panel>

        <footer className="text-[10px] font-mono text-faint pb-8">
          AG WORKFORCE · local-first AI organisation · this page is a static demo build —
          the live system is private and self-hosted.
        </footer>
      </div>
    </div>
  );
}
