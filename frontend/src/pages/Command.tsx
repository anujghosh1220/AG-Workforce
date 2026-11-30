import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { api } from "../lib/api";
import { useOrg } from "../store";
import {
  AgentAvatar, Badge, Btn, EmptyState, Panel, Progress, StatusDot,
  statusMeta, missionTone, fmtClock,
} from "../components/ui";

function Clock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(t);
  }, []);
  return (
    <div className="text-right">
      <div className="font-mono text-[10px] text-faint tracking-[0.2em]">LOCAL TIME</div>
      <div className="font-mono text-sm text-ink tabular">{now.toLocaleTimeString()}</div>
      <div className="font-mono text-[10px] text-faint">{now.toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" })}</div>
    </div>
  );
}

const SUGGESTIONS = [
  "Research our market and identify the top three opportunities",
  "Review recent missions and summarise what the organisation learned",
  "Analyse a competitor landscape for our primary business",
  "Prepare a status briefing on all active work",
];

/* Format raw SSE event names into readable activity lines. */
function describeEvent(e: { event: string; data: any }): { label: string; detail: string; bad: boolean } {
  const d = e.data ?? {};
  const who = d.agent_id ?? d.agent ?? "";
  const title = d.title ?? d.mission_title ?? d.subject ?? "";
  switch (e.event) {
    case "agent_status":
      return { label: `${who || "unit"} → ${String(d.status ?? "").toLowerCase()}`, detail: title, bad: d.status === "FAILED" || d.status === "ERROR" };
    case "task_update":
      return { label: `task ${String(d.status ?? "").toLowerCase()}`, detail: [who, title].filter(Boolean).join(" · "), bad: d.status === "FAILED" };
    case "mission_update":
      return { label: `mission ${String(d.status ?? "").toLowerCase()}`, detail: title, bad: d.status === "FAILED" };
    case "collaboration.message.created":
      return { label: "collab message", detail: `${d.msg_type ?? "msg"} · ${who}`, bad: d.msg_type === "CHALLENGE" || d.msg_type === "DISAGREEMENT" };
    case "notification":
      return { label: "notification", detail: d.title ?? "", bad: d.priority === "critical" };
    default:
      return { label: e.event.replace(/[._]/g, " "), detail: title || String(d.mission_id ?? ""), bad: false };
  }
}

export default function Command({ goMission, goAgent, goFeed, goMissions }: {
  goMission: (id: number) => void; goAgent: (id: string) => void;
  goFeed?: () => void; goMissions?: () => void;
}) {
  const agents = useOrg(s => s.agents);
  const status = useOrg(s => s.status);
  const missions = useOrg(s => s.missions);
  const liveEvents = useOrg(s => s.liveEvents);
  const notifications = useOrg(s => s.notifications);
  const refreshMissions = useOrg(s => s.refreshMissions);
  const refreshNotifications = useOrg(s => s.refreshNotifications);
  const refreshStatus = useOrg(s => s.refreshStatus);
  const [instruction, setInstruction] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const streamRef = useRef<HTMLDivElement>(null);
  const nearBottom = useRef(true);
  const inputRef = useRef<HTMLInputElement>(null);

  // "/" focuses the directive line — the command centre's primary action.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (e.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(tag)) {
        e.preventDefault(); inputRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    refreshMissions(); refreshNotifications(); refreshStatus();
    const t = setInterval(() => { refreshStatus(); refreshMissions(); }, 15000);
    return () => clearInterval(t);
  }, []);

  // Auto-scroll telemetry only when the founder is already near the bottom.
  useEffect(() => {
    const el = streamRef.current;
    if (el && nearBottom.current) el.scrollTo({ top: el.scrollHeight });
  }, [liveEvents.length]);

  async function submit(e?: FormEvent, text?: string) {
    e?.preventDefault();
    const cmd = (text ?? instruction).trim();
    if (!cmd || busy) return;
    setBusy(true); setErr("");
    try {
      const r = await api.command(cmd);
      setInstruction("");
      goMission(r.mission.id);
    } catch (ex: any) {
      setErr(ex.message);
    } finally {
      setBusy(false);
      refreshMissions();
    }
  }

  const activeMissions = missions.filter(m => ["QUEUED", "PLANNING", "RUNNING"].includes(m.status));
  const recentDone = missions.filter(m => ["COMPLETED", "FAILED"].includes(m.status)).slice(0, 4);
  const attention = notifications.filter(n => ["high", "critical"].includes(n.priority) && !n.read).slice(0, 5);
  const busyAgents = agents.filter(a => statusMeta(a.status).active && a.enabled);
  const coreOk = status?.ollama_available;

  return (
    <div className="p-6 space-y-5 max-w-[1440px] mx-auto">
      {/* ── Executive header ─────────────────────────────── */}
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div>
          <div className="font-mono text-[10px] tracking-[0.3em] text-accent/60">AG//WORKFORCE</div>
          <h1 className="text-2xl font-semibold text-ink tracking-tight mt-1">Command Deck</h1>
          <p className="text-[11px] font-mono text-dim mt-1">
            {busyAgents.length} unit{busyAgents.length === 1 ? "" : "s"} engaged · {activeMissions.length} operation{activeMissions.length === 1 ? "" : "s"} in flight
          </p>
        </div>
        <Clock />
      </div>

      {/* ── Organisation health strip ───────────────────── */}
      <div className="glass rounded-lg px-5 py-3 flex items-center gap-x-6 gap-y-2 flex-wrap">
        <div className="flex items-center gap-2">
          <StatusDot status={coreOk ? "COMPLETED" : "ERROR"} size={9} />
          <span className="font-mono text-[10.5px] text-dim tracking-wider">CORE {coreOk ? "LINKED" : "OFFLINE"}</span>
        </div>
        <div className="h-4 w-px bg-edge2 hidden sm:block" />
        <div className="font-mono text-[10.5px] text-dim">
          <span className="text-ink tabular">{status?.agents_active ?? 0}</span>/{status?.agents_total ?? agents.length} UNITS ACTIVE
        </div>
        <div className="h-4 w-px bg-edge2 hidden sm:block" />
        <div className="font-mono text-[10.5px] text-dim">
          <span className="text-ink tabular">{status?.missions_active ?? activeMissions.length}</span> ACTIVE MISSIONS
        </div>
        <div className="h-4 w-px bg-edge2 hidden sm:block" />
        <div className="font-mono text-[10.5px] text-dim">
          <span className="text-ink tabular">{((status?.tokens_used_total ?? 0) / 1000).toFixed(1)}k</span> TOKENS LIFETIME
        </div>
        {status?.models && (
          <>
            <div className="h-4 w-px bg-edge2 hidden sm:block" />
            <div className="font-mono text-[10.5px] text-faint truncate max-w-[220px]" title={JSON.stringify(status.models)}>
              {Array.isArray(status.models)
              ? status.models.map((m: any) => m?.name ?? String(m)).join(" · ")
              : "models loaded"}
            </div>
          </>
        )}
      </div>

      {/* ── Directive input — the focal element ─────────── */}
      <Panel pad={false} className="overflow-hidden">
        <form onSubmit={submit} className="p-5">
          <div className="flex items-center gap-3">
            <span className={`font-mono text-accent text-base ${busy ? "blink-soft" : ""}`}>❯</span>
            <input
              ref={inputRef}
              autoFocus
              value={instruction}
              onChange={e => setInstruction(e.target.value)}
              placeholder="Issue a directive to the organisation…"
              className="flex-1 bg-transparent outline-none text-[16px] text-ink placeholder:text-faint font-sans"
              disabled={busy}
              aria-label="Mission directive"
            />
            <Btn variant="solid" type="submit" disabled={busy || !instruction.trim()} className="!px-5 !py-2.5">
              {busy ? "DISPATCHING…" : "EXECUTE"}
            </Btn>
          </div>
          {err && <div className="text-bad text-[12px] font-mono pl-7 mt-2">{err}</div>}
          <div className="flex flex-wrap gap-2 pl-7 mt-3">
            {SUGGESTIONS.map(s => (
              <button key={s} type="button" onClick={() => submit(undefined, s)} disabled={busy}
                className="chip !normal-case !tracking-normal !text-[11px] !font-sans">
                {s.length > 64 ? s.slice(0, 64) + "…" : s}
              </button>
            ))}
          </div>
        </form>
      </Panel>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        {/* ── Active operations ─────────────────────────── */}
        <Panel title="Active Operations" className="lg:col-span-1" pad={false}>
          <div className="p-3 space-y-2 max-h-[340px] overflow-y-auto">
            {activeMissions.length === 0 && (
              <EmptyState title="No active operations" hint="Issue a directive above — the organisation will plan and execute it." />
            )}
            <AnimatePresence initial={false}>
              {activeMissions.slice(0, 6).map(m => (
                <motion.button key={m.id} layout
                  initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
                  onClick={() => goMission(m.id)}
                  className="w-full text-left glass glass-hover rounded-lg p-3.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[12.5px] font-semibold text-ink truncate">{m.title}</span>
                    <Badge tone={missionTone(m.status)}>{m.status}</Badge>
                  </div>
                  <div className="flex items-center gap-3 mt-2">
                    <Progress
                      value={m.task_count ? (m.task_done_count ?? 0) / m.task_count * 100 : 0}
                      max={100} tone="accent" className="flex-1 !h-[3px]" />
                    <span className="text-[10px] font-mono text-faint shrink-0 tabular">
                      {m.task_done_count ?? 0}/{m.task_count ?? "…"}
                    </span>
                  </div>
                  <div className="text-[10px] font-mono text-faint mt-1.5">
                    OP-{String(m.id).padStart(4, "0")} · {fmtClock(m.created_at)}
                  </div>
                </motion.button>
              ))}
              {activeMissions.length > 6 && goMissions && (
                <button onClick={goMissions}
                  className="w-full text-center text-[10px] font-mono text-accent hover:text-accent2 py-1.5 transition-colors">
                  +{activeMissions.length - 6} more — view all operations →
                </button>
              )}
            </AnimatePresence>
          </div>
        </Panel>

        {/* ── Requires attention + recently closed ───────── */}
        <div className="space-y-5">
          <Panel title="Requires Attention" pad={false}>
            <div className="p-3 space-y-2 max-h-[180px] overflow-y-auto">
              {attention.length === 0 && (
                <div className="text-[12px] text-faint font-mono py-4 text-center">All clear — nothing pending</div>
              )}
              {attention.map(n => (
                <button key={n.id} onClick={goFeed}
                  className="w-full text-left glass rounded-lg p-3 hover:border-warn/30 transition-colors">
                  <div className="flex items-center gap-2">
                    <Badge tone={n.priority === "critical" ? "bad" : "warn"}>{n.priority}</Badge>
                    <span className="text-[12px] font-semibold text-ink truncate">{n.title}</span>
                  </div>
                  <div className="text-[11px] text-dim mt-1 line-clamp-2">{n.body}</div>
                </button>
              ))}
            </div>
          </Panel>

          <Panel title="Recently Closed" pad={false}>
            <div className="p-3 space-y-1.5">
              {recentDone.length === 0 && (
                <div className="text-[12px] text-faint font-mono py-3 text-center">No closed operations yet</div>
              )}
              {recentDone.map(m => (
                <button key={m.id} onClick={() => goMission(m.id)}
                  className="w-full flex items-center gap-3 text-left rounded-md px-2 py-1.5 hover:bg-white/[0.03] transition-colors">
                  <StatusDot status={m.status} size={7} />
                  <span className="flex-1 text-[11.5px] text-inkdim truncate">{m.title}</span>
                  <span className="text-[10px] font-mono text-faint tabular">{fmtClock(m.completed_at ?? m.created_at)}</span>
                </button>
              ))}
            </div>
          </Panel>
        </div>

        {/* ── Live telemetry ────────────────────────────── */}
        <Panel title="Live Telemetry" className="lg:col-span-1" pad={false}>
          <div ref={streamRef}
            onScroll={e => {
              const el = e.currentTarget;
              nearBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 60;
            }}
            className="h-[300px] overflow-y-auto p-3 font-mono text-[10.5px] space-y-1">
            {liveEvents.length === 0 && (
              <div className="text-faint py-6 text-center">Awaiting telemetry…</div>
            )}
            {liveEvents.slice(-50).map((e, i) => {
              const d = describeEvent(e);
              return (
                <motion.div key={`${e.ts}-${i}`} initial={{ opacity: 0, x: -4 }} animate={{ opacity: 1, x: 0 }}
                  className="flex gap-2 items-baseline">
                  <span className="text-faint shrink-0 tabular">{fmtClock(new Date(e.ts).toISOString())}</span>
                  <span className={`shrink-0 ${d.bad ? "text-bad" : "text-accent/90"}`}>{d.label}</span>
                  <span className="text-dim truncate">{d.detail}</span>
                </motion.div>
              );
            })}
          </div>
        </Panel>
      </div>

      {/* ── Workforce floor ─────────────────────────────── */}
      <Panel title="Unit Status" pad={false}>
        <div className="p-4 grid grid-cols-1 sm:grid-cols-3 lg:grid-cols-5 xl:grid-cols-6 gap-2">
          <AnimatePresence initial={false}>
            {agents.map(a => {
              const m = statusMeta(a.enabled ? a.status : "PAUSED");
              return (
                <motion.button key={a.id} layout
                  initial={{ opacity: 0 }} animate={{ opacity: 1 }}
                  onClick={() => goAgent(a.id)} title={`${a.name} — ${a.role ?? a.division}`}
                  className="glass glass-hover rounded-lg p-3 text-left flex items-center gap-3">
                  <AgentAvatar id={a.id} name={a.name} size={34} ring={m.active} />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5">
                      <StatusDot status={a.enabled ? a.status : "PAUSED"} size={6} />
                      <span className="text-[11.5px] font-semibold text-ink truncate">{a.name}</span>
                    </div>
                    <div className="text-[9px] font-mono uppercase tracking-wider mt-0.5 truncate" style={{ color: m.color }}>
                      {m.label}
                      {a.current_task_id ? ` · #${a.current_task_id}` : ""}
                    </div>
                  </div>
                </motion.button>
              );
            })}
          </AnimatePresence>
        </div>
      </Panel>
    </div>
  );
}
