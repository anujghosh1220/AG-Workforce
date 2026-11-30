import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../lib/api";
import { useOrg } from "../store";
import { Btn, EmptyState, Select, StatusDot, toast } from "../components/ui";

const MSG_STYLE: Record<string, { color: string; label: string }> = {
  FINDING: { color: "#34d399", label: "FINDING" },
  QUESTION: { color: "#fbbf24", label: "QUESTION" },
  CLARIFICATION_REQUEST: { color: "#fbbf24", label: "CLARIFY?" },
  ANSWER: { color: "#22d3ee", label: "ANSWER" },
  CHALLENGE: { color: "#fb7185", label: "CHALLENGE" },
  EVIDENCE_REQUEST: { color: "#fb923c", label: "EVIDENCE?" },
  EVIDENCE_RESPONSE: { color: "#34d399", label: "EVIDENCE" },
  RECOMMENDATION: { color: "#a78bfa", label: "RECOMMEND" },
  HANDOFF: { color: "#60a5fa", label: "HANDOFF" },
  STATUS_UPDATE: { color: "#94a3b8", label: "STATUS" },
  AGREEMENT: { color: "#34d399", label: "AGREE" },
  DISAGREEMENT: { color: "#fb7185", label: "DISAGREE" },
};
const FALLBACK = { color: "#94a3b8", label: "MSG" };

const STATUS_COLOR: Record<string, string> = {
  pending: "#fbbf24", delivered: "#22d3ee", acknowledged: "#a78bfa", resolved: "#34d399",
};

function fmtTs(ts: string) {
  if (!ts) return "";
  try { return new Date(ts).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }); }
  catch { return ts.slice(11, 19); }
}

export default function Comms() {
  const missions = useOrg(s => s.missions);
  const liveEvents = useOrg(s => s.liveEvents);
  const refreshMissions = useOrg(s => s.refreshMissions);
  const [missionId, setMissionId] = useState<number | null>(null);
  const [messages, setMessages] = useState<any[]>([]);
  const [threads, setThreads] = useState<any[]>([]);
  const [activity, setActivity] = useState<any>(null);
  const [selThread, setSelThread] = useState<number | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => { refreshMissions(); }, [refreshMissions]);

  useEffect(() => {
    if (missionId == null && missions.length) {
      const active = missions.find(m => ["PLANNING", "RUNNING", "QUEUED"].includes(m.status));
      setMissionId((active ?? missions[0]).id);
    }
  }, [missions, missionId]);

  const load = useCallback(async () => {
    if (missionId == null) return;
    const mid = missionId;
    try {
      const [msgs, th, act] = await Promise.all([
        api.commsMessages(mid),
        api.commsThreads(mid),
        api.commsActivity(mid),
      ]);
      if (missionIdRef.current !== mid) return;
      setMessages(msgs.messages);
      setThreads(th.threads);
      setActivity(act);
    } catch { /* endpoint may 404 for old missions */ }
  }, [missionId]);

  const missionIdRef = useRef<number | null>(missionId);
  missionIdRef.current = missionId;

  useEffect(() => {
    setMessages([]); setThreads([]); setActivity(null); setSelThread(null);
  }, [missionId]);

  useEffect(() => { load(); }, [load]);

  const lastCollab = useRef(0);
  useEffect(() => {
    const ev = liveEvents[liveEvents.length - 1];
    if (ev && ev.event.startsWith("collaboration.") && ev.ts !== lastCollab.current) {
      lastCollab.current = ev.ts;
      load();
    }
  }, [liveEvents, load]);

  const mission = missions.find(m => m.id === missionId);
  const isLive = mission && ["PLANNING", "RUNNING", "QUEUED"].includes(mission.status);
  useEffect(() => {
    if (!isLive) return;
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, [isLive, load]);

  const nearBottom = useRef(true);
  const lastMsgId = useRef(0);
  useEffect(() => {
    const el = bottomRef.current?.parentElement;
    if (el) {
      el.onscroll = () => {
        nearBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
      };
    }
  }, []);
  useEffect(() => {
    const last = messages[messages.length - 1];
    const newId = last?.id ?? 0;
    if (newId !== lastMsgId.current) {
      lastMsgId.current = newId;
      if (nearBottom.current) bottomRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [messages]);

  const threadMsgs = useMemo(() => {
    if (selThread == null) return messages;
    return messages.filter(m => m.thread_id === selThread || m.id === selThread);
  }, [messages, selThread]);

  const stats = activity?.stats;
  const agents = activity?.agents ?? {};
  const waiting = Object.entries(agents).filter(([, a]: any) => a.waiting_on?.length > 0);

  return (
    <div className="h-full flex flex-col">
      {/* Header + mission selector */}
      <div className="px-6 pt-5 pb-3 flex items-center justify-between gap-4 flex-wrap">
        <div>
          <h1 className="text-xl font-semibold text-ink tracking-tight">Collaboration Mesh</h1>
          <p className="text-[11px] font-mono text-dim mt-0.5">agent-to-agent protocol · threads · evidence challenges</p>
        </div>
        <div className="flex items-center gap-2">
          {isLive && <span className="flex items-center gap-1.5 text-[10px] font-mono text-ok"><StatusDot status="EXECUTING" size={6} />LIVE</span>}
          <Select value={missionId ?? ""} onChange={e => { setMissionId(Number(e.target.value)); setSelThread(null); }}
            className="!w-auto !py-1.5 !text-[11px] !max-w-[340px]">
            {missions.map(m => (
              <option key={m.id} value={m.id}>#{m.id} {m.title?.slice(0, 50)} [{m.status}]</option>
            ))}
          </Select>
        </div>
      </div>

      {/* Overview stats */}
      {stats && (
        <div className="px-6 pb-3 flex flex-wrap gap-2 text-[10px] font-mono">
          {[
            ["MSGS", stats.total_messages, "#38bdf8"],
            ["THREADS", stats.total_threads, "#a78bfa"],
            ["OPEN", stats.open_threads, "#fbbf24"],
            ["RESOLVED", stats.resolved_threads, "#34d399"],
            ["CONFLICTS", stats.unresolved_conflicts, "#fb7185"],
            ["BLOCKED", stats.blocked_tasks, "#fb923c"],
            ["TOKENS", stats.token_cost, "#94a3b8"],
          ].map(([k, v, c]: any) => (
            <span key={k} className="border border-edge rounded-md px-2.5 py-1 bg-white/[0.02]" style={{ color: c as string }}>
              {k} <b className="tabular">{v}</b>
            </span>
          ))}
        </div>
      )}

      <div className="flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-[300px_1fr] gap-3 px-6 pb-6">
        {/* Left: threads + agent activity */}
        <div className="flex flex-col gap-3 min-h-0 overflow-y-auto">
          <div className="panel p-3">
            <div className="text-[10px] font-mono text-faint mb-2 tracking-[0.18em]">DISCUSSIONS</div>
            {threads.length === 0 && <div className="text-[11px] text-dim font-mono py-2">no collaboration yet</div>}
            {threads.map(t => (
              <button
                key={t.thread_id}
                onClick={() => setSelThread(selThread === t.thread_id ? null : t.thread_id)}
                className={`w-full text-left mb-1.5 rounded-lg border px-2.5 py-2 text-[11px] font-mono transition-colors ${
                  selThread === t.thread_id ? "border-accent/50 bg-accent/10" : "border-edge bg-white/[0.02] hover:border-edge2"
                }`}
              >
                <div className="flex justify-between items-center">
                  <span className="text-ink">#{t.thread_id}</span>
                  <span style={{ color: t.status === "resolved" ? "#34d399" : t.has_conflict ? "#fb7185" : "#fbbf24" }}>
                    {t.status === "resolved" ? "RESOLVED" : t.has_conflict ? "CONFLICT" : "OPEN"}
                  </span>
                </div>
                <div className="text-dim truncate mt-0.5">{t.participants.join(" ⇄ ")}</div>
                <div className="text-faint mt-0.5">{t.message_count} msgs · depth {t.max_depth}</div>
              </button>
            ))}
          </div>

          <div className="panel p-3">
            <div className="text-[10px] font-mono text-faint mb-2 tracking-[0.18em]">AGENT ACTIVITY</div>
            {Object.keys(agents).length === 0 && <div className="text-[11px] text-dim font-mono">no agent comms</div>}
            {Object.entries(agents).map(([id, a]: any) => (
              <div key={id} className="mb-2 text-[11px] font-mono">
                <div className="flex justify-between">
                  <span className="text-ink">{id}</span>
                  <span className="text-dim tabular">{a.messages_sent}↑ {a.messages_received}↓</span>
                </div>
                {a.waiting_on?.length > 0 && (
                  <div className="text-amber-400/90 truncate">
                    waiting: {a.waiting_on[0].msg_type} → {a.waiting_on[0].to}
                  </div>
                )}
                {a.challenges_raised > 0 && <div className="text-red-400/80">challenges: {a.challenges_raised}</div>}
              </div>
            ))}
            {waiting.length > 0 && (
              <div className="mt-2 text-[10px] font-mono text-amber-400 border-t border-edge pt-2">
                {waiting.length} agent(s) awaiting responses
              </div>
            )}
          </div>
        </div>

        {/* Right: timeline */}
        <div className="panel flex flex-col min-h-0">
          <div className="px-4 py-2.5 border-b hairline flex items-center justify-between">
            <span className="text-[10px] font-mono text-faint tracking-[0.18em]">
              {selThread ? `THREAD #${selThread}` : "MISSION TIMELINE"}
            </span>
            {selThread != null && (
              <Btn variant="ok" className="!py-1 !px-2.5 !text-[10px]" onClick={async () => {
                try { await api.commsResolveThread(selThread); load(); toast("ok", "Thread resolved"); }
                catch (e: any) { toast("err", e?.message ?? "resolve failed"); }
              }}>
                Resolve Thread
              </Btn>
            )}
          </div>
          <div className="flex-1 overflow-y-auto p-3 space-y-2">
            {threadMsgs.length === 0 && (
              <EmptyState title="No messages" hint={selThread ? "This thread has no messages." : "No collaboration recorded for this mission yet."} />
            )}
            {threadMsgs.map(m => {
              const st = MSG_STYLE[m.msg_type] ?? FALLBACK;
              const isExec = m.from === "executive" || m.to === "executive";
              return (
                <div key={m.id} className={`rounded-lg border px-3.5 py-2.5 text-[11px] font-mono transition-colors ${
                  isExec ? "border-accent/25 bg-accent/[0.06]" : "border-edge bg-white/[0.02] hover:border-edge2"
                }`}>
                  <div className="flex items-center gap-2 flex-wrap">
                    <span style={{ color: st.color }} className="font-semibold">{st.label}</span>
                    <span className="text-ink">{m.from}</span>
                    <span className="text-faint">→</span>
                    <span className="text-ink">{m.to}</span>
                    {m.parent_id && <span className="text-faint">↳#{m.parent_id}</span>}
                    <span className="ml-auto" style={{ color: STATUS_COLOR[m.status] ?? "#94a3b8" }}>
                      {(m.status ?? "").toUpperCase()}
                    </span>
                    <span className="text-faint tabular">{fmtTs(m.created_at)}</span>
                  </div>
                  {m.subject && <div className="text-inkdim mt-1">{m.subject}</div>}
                  <div className="text-inkdim/80 mt-0.5 whitespace-pre-wrap break-words">{m.body}</div>
                </div>
              );
            })}
            <div ref={bottomRef} />
          </div>
        </div>
      </div>
    </div>
  );
}
