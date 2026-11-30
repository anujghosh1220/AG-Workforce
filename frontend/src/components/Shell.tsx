import { useEffect, useState, type ReactNode } from "react";
import { motion } from "framer-motion";
import { useOrg } from "../store";
import { StatusDot, isAgentActive } from "./ui";

export type View =
  | { name: "command" } | { name: "network" } | { name: "agents" }
  | { name: "agent"; id: string } | { name: "missions" } | { name: "mission"; id: number }
  | { name: "brain" } | { name: "feed" } | { name: "founder" } | { name: "settings" }
  | { name: "outputs" };

/* Inline stroke icons — 16px, consistent weight. Every icon MUST be wrapped
   in the <svg> root below; bare <circle>/<path> children render as invalid
   HTML tags and React warns "unrecognized in this browser". */
const I = ({ size = 15, children }: { size?: number; children: ReactNode }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" className="shrink-0" aria-hidden="true">
    {children}
  </svg>
);
const ICONS: Record<string, ReactNode> = {
  command: <I><path d="M4 17l6-5-6-5M12 19h8" /></I>,
  network: <I><circle cx="6" cy="6" r="2.4" /><circle cx="18" cy="6" r="2.4" /><circle cx="12" cy="18" r="2.4" /><path d="M8 7.5l3.2 8M16 7.5l-3.2 8M8.4 6h7.2" /></I>,
  agents: <I><circle cx="12" cy="8" r="3.4" /><path d="M5 20c.8-3.4 3.6-5 7-5s6.2 1.6 7 5" /></I>,
  missions: <I><path d="M4 6h16M4 12h16M4 18h10" /><circle cx="19" cy="18" r="2" /></I>,
  brain: <I><path d="M9.5 3A3 3 0 0 0 6.6 5.6 3.4 3.4 0 0 0 4 9a3.4 3.4 0 0 0 2.9 3.3A3 3 0 0 0 9.5 15a3 3 0 0 0 2.9-2.7A3.4 3.4 0 0 0 15.4 9a3.4 3.4 0 0 0-2.3-3.4A3 3 0 0 0 9.5 3z" /><path d="M12 3v12M8 7h8" opacity=".5" /></I>,
  feed: <I><path d="M3 12h4l2-7 4 14 2-7h6" /></I>,
  founder: <I><path d="M12 3l2.4 5.2 5.6.7-4.1 3.9 1.1 5.6L12 15.8 7 18.4l1.1-5.6L4 8.9l5.6-.7z" /></I>,
  settings: <I><circle cx="12" cy="12" r="3" /><path d="M12 2v3M12 19v3M4.2 4.2l2.1 2.1M17.7 17.7l2.1 2.1M2 12h3M19 12h3M4.2 19.8l2.1-2.1M17.7 6.3l2.1-2.1" /></I>,
  outputs: <I><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" /><path d="M14 3v5h5M9 13h6M9 17h4" /></I>,
};

const NAV: { key: string; label: string; sub: string; view: View; icon: string }[] = [
  { key: "01", label: "COMMAND",  sub: "executive deck",    view: { name: "command" },  icon: "command"  },
  { key: "02", label: "MESH",     sub: "agent topology",    view: { name: "network" },  icon: "network"  },
  { key: "03", label: "WORKFORCE",sub: "unit profiles",     view: { name: "agents" },   icon: "agents"   },
  { key: "04", label: "OPERATIONS",sub: "mission ledger",   view: { name: "missions" }, icon: "missions" },
  { key: "05", label: "CORTEX",   sub: "shared memory",     view: { name: "brain" },    icon: "brain"    },
  { key: "06", label: "SIGNALS",  sub: "intelligence feed", view: { name: "feed" },     icon: "feed"     },
  { key: "07", label: "FOUNDER",  sub: "directive console", view: { name: "founder" },  icon: "founder"  },
  { key: "08", label: "CONFIG",   sub: "system parameters", view: { name: "settings" }, icon: "settings" },
  { key: "09", label: "OUTPUTS",  sub: "reports & drafts",  view: { name: "outputs" },  icon: "outputs"  },
];

function useClock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(t);
  }, []);
  return now;
}

export default function Shell({ view, setView, children }: {
  view: View; setView: (v: View) => void; children: ReactNode;
}) {
  const agents = useOrg(s => s.agents);
  const status = useOrg(s => s.status);
  const unread = useOrg(s => s.unread);
  const username = useOrg(s => s.username);
  const liveCount = useOrg(s => s.liveEvents.length);
  const active = agents.filter(isAgentActive).length;
  const now = useClock();

  const isActive = (v: View) => {
    if (v.name === view.name) return true;
    if (v.name === "agents" && view.name === "agent") return true;
    if (v.name === "missions" && view.name === "mission") return true;
    return false;
  };

  return (
    <div className="h-full flex">
      {/* Sidebar */}
      <aside className="w-[64px] md:w-[228px] shrink-0 border-r border-edge bg-abyss/80 backdrop-blur flex flex-col relative z-10">
        <div className="absolute inset-0 ambient-glow pointer-events-none opacity-60" />
        <div className="px-3 md:px-5 pt-6 pb-5 border-b border-edge relative flex md:block justify-center">
          <div className="flex items-center gap-2.5">
            <span className="w-7 h-7 rounded-md bg-gradient-to-br from-accent/30 to-violet/20 border border-accent/30 flex items-center justify-center">
              <span className="font-mono text-[11px] font-bold text-accent">A</span>
            </span>
            <div className="hidden md:block">
              <div className="font-mono text-[9.5px] tracking-[0.32em] text-accent/60 leading-none">AG//WORKFORCE</div>
              <div className="text-[13px] font-semibold text-ink tracking-wide mt-1">COMMAND DECK</div>
            </div>
          </div>
        </div>
        <nav className="flex-1 py-3 overflow-y-auto relative">
          {NAV.map(n => {
            const on = isActive(n.view);
            return (
              <button key={n.key} onClick={() => setView(n.view)} aria-current={on ? "page" : undefined}
                aria-label={n.label} title={n.sub}
                className={`relative w-full text-left px-3 md:px-4 py-2 flex flex-col items-center md:flex-row md:items-center gap-0.5 md:gap-3 transition-colors group ${
                  on ? "text-ink" : "text-dim hover:text-inkdim hover:bg-white/[0.02]"
                }`}>
                {on && (
                  <motion.span layoutId="nav-pill"
                    className="absolute left-0 top-1/2 -translate-y-1/2 w-[3px] h-6 rounded-r bg-accent shadow-[0_0_12px_rgba(56,189,248,0.6)]"
                    transition={{ type: "spring", stiffness: 500, damping: 40 }} />
                )}
                <span className={`transition-colors ${on ? "text-accent" : "text-faint group-hover:text-dim"}`}>
                  {ICONS[n.icon]}
                </span>
                <span className="flex-1 min-w-0 hidden md:block">
                  <span className="block text-[11.5px] font-semibold tracking-[0.12em]">{n.label}</span>
                  <span className="block text-[9.5px] text-faint truncate">{n.sub}</span>
                </span>
                {/* Mobile: persistent micro-label under the icon (touch has no hover). */}
                <span className="md:hidden text-[8px] font-mono tracking-wider text-faint leading-none">
                  {n.label}
                </span>
                {n.key === "06" && unread > 0 && (
                  <span className="min-w-[18px] h-[18px] px-1 rounded-full bg-accent/15 border border-accent/40 text-accent text-[9px] font-mono font-bold flex items-center justify-center">
                    {unread > 99 ? "99+" : unread}
                  </span>
                )}
                {n.key === "02" && active > 0 && (
                  <span className="w-1.5 h-1.5 rounded-full bg-ok node-active" title={`${active} units active`} />
                )}
              </button>
            );
          })}
        </nav>
        <div className="px-3 md:px-4 py-4 border-t border-edge space-y-2 relative">
          <div className="hidden md:flex items-center justify-between text-[10px] font-mono text-faint">
            <span className="flex items-center gap-2">
              <StatusDot status={status?.ollama_available ? "COMPLETED" : "ERROR"} size={7} />
              CORE {status?.ollama_available ? "LINKED" : "OFFLINE"}
            </span>
            <span className="tabular">{now.toLocaleTimeString([], { hour12: false })}</span>
          </div>
          <div className="hidden md:flex items-center justify-between text-[10px] font-mono text-faint">
            <span className="flex items-center gap-2">
              <StatusDot status={active > 0 ? "EXECUTING" : "IDLE"} size={7} />
              {active}/{agents.length} UNITS ACTIVE
            </span>
            {liveCount > 0 && <span className="text-accent/70">{liveCount} EV</span>}
          </div>
          <div className="flex md:hidden flex-col items-center gap-1.5 text-[8px] font-mono">
            <StatusDot status={status?.ollama_available ? "COMPLETED" : "ERROR"} size={7} />
            <StatusDot status={active > 0 ? "EXECUTING" : "IDLE"} size={7} />
          </div>
          <div className="hidden md:flex items-center gap-2 text-[10px] font-mono">
            <span className="w-1.5 h-1.5 rounded-full bg-ok" />
            <span className="text-faint">OWNER</span>
            <span className="text-accent tracking-widest">{username.toUpperCase()}</span>
            <span className="text-faint">· LOCAL</span>
          </div>
        </div>
      </aside>

      {/* Main */}
      <main className="flex-1 overflow-y-auto relative">
        <div className="absolute inset-0 grid-bg pointer-events-none opacity-50" />
        <div className="absolute inset-0 ambient-glow pointer-events-none" />
        <div className="relative min-h-full">{children}</div>
      </main>
    </div>
  );
}
