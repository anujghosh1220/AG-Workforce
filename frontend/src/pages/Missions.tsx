import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { useOrg } from "../store";
import {
  Badge, Btn, Chip, EmptyState, ErrorState, Markdown, PageHeader, Panel,
  Progress, Skeleton, StatusDot, statusMeta, missionTone, taskTone, fmtTime, toast,
} from "../components/ui";

export function MissionsList({ goMission }: { goMission: (id: number) => void }) {
  const missions = useOrg(s => s.missions);
  const refreshMissions = useOrg(s => s.refreshMissions);
  const [filter, setFilter] = useState<"all" | "active" | "done">("all");
  useEffect(() => { refreshMissions(); }, []);

  const shown = missions.filter(m =>
    filter === "all" ? true :
    filter === "active" ? ["QUEUED", "PLANNING", "RUNNING"].includes(m.status) :
    ["COMPLETED", "FAILED", "CANCELLED"].includes(m.status));

  return (
    <div className="p-6 max-w-[1100px] mx-auto space-y-5">
      <PageHeader title="Operations" sub={`${missions.length} operations on record`} />

      <div className="flex gap-2">
        {([["all", "All"], ["active", "Active"], ["done", "Closed"]] as const).map(([k, l]) => (
          <Chip key={k} active={filter === k} onClick={() => setFilter(k)}>{l}</Chip>
        ))}
      </div>

      <div className="space-y-2">
        {shown.map(m => {
          const pct = m.task_count ? Math.round(((m.task_done_count ?? 0) / m.task_count) * 100) : 0;
          return (
            <button key={m.id} onClick={() => goMission(m.id)}
              className="w-full glass glass-hover rounded-xl p-4 text-left">
              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-3 min-w-0">
                  <span className="font-mono text-[10.5px] text-faint tabular">OP-{String(m.id).padStart(4, "0")}</span>
                  <span className="text-[13.5px] font-semibold text-ink truncate">{m.title}</span>
                </div>
                <Badge tone={missionTone(m.status)}>{m.status}</Badge>
              </div>
              <div className="flex items-center gap-3 mt-2.5">
                <Progress value={pct} max={100}
                  tone={m.status === "FAILED" ? "bad" : m.status === "COMPLETED" ? "ok" : "accent"}
                  className="flex-1 !h-[3px]" />
                <span className="text-[10px] font-mono text-faint tabular shrink-0">
                  {m.task_done_count ?? 0}/{m.task_count ?? "?"} tasks · {pct}%
                </span>
              </div>
              <div className="text-[10px] font-mono text-faint mt-1.5">
                initiated {fmtTime(m.created_at)}
                {m.completed_at && ` · closed ${fmtTime(m.completed_at)}`}
              </div>
            </button>
          );
        })}
        {shown.length === 0 && (
          <Panel><EmptyState
            title={missions.length === 0 ? "No missions yet" : "Nothing in this view"}
            hint={missions.length === 0 ? "Issue a directive from COMMAND to begin operations." : "Try a different filter."}
          /></Panel>
        )}
      </div>
    </div>
  );
}

export function MissionDetail({ id, back }: { id: number; back: () => void }) {
  const [data, setData] = useState<any>(null);
  const [loadErr, setLoadErr] = useState("");
  const [cancelling, setCancelling] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const [actionErr, setActionErr] = useState("");

  const statusRef = useRef("");
  const load = () => api.mission(id)
    .then(d => {
      setData(d); setLoadErr("");
      statusRef.current = d?.mission?.status ?? "";
    })
    .catch(e => setLoadErr(e?.message ?? "failed to load"));
  useEffect(() => {
    setData(null); setLoadErr(""); statusRef.current = "";
    load();
    const t = setInterval(() => {
      if (!["COMPLETED", "FAILED", "CANCELLED"].includes(statusRef.current)) load();
    }, 4000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  if (loadErr && !data) return (
    <div className="p-6 max-w-[1200px] mx-auto">
      <button onClick={back} className="text-[11px] font-mono text-dim hover:text-accent">← mission ledger</button>
      <Panel className="mt-4"><ErrorState message={`Failed to load mission: ${loadErr}`} onRetry={load} /></Panel>
    </div>
  );
  if (!data) return (
    <div className="p-6 max-w-[1200px] mx-auto space-y-4">
      <Skeleton lines={2} className="h-8" />
      <Skeleton lines={10} className="h-96" />
    </div>
  );
  const m = data.mission;
  const tasks = data.tasks ?? [];
  const messages = (data.messages ?? []).filter((x: any) => x.kind !== "tool_call");

  async function cancel() {
    setCancelling(true); setActionErr("");
    try { await api.cancelMission(id); await load(); toast("ok", "Mission abort requested"); }
    catch (e: any) { setActionErr(e?.message ?? "cancel failed"); toast("err", e?.message ?? "cancel failed"); }
    finally { setCancelling(false); }
  }

  async function retry() {
    setRetrying(true); setActionErr("");
    try { await api.retryMission(id); await load(); toast("ok", "Retry dispatched"); }
    catch (e: any) { setActionErr(e?.message ?? "retry failed"); toast("err", e?.message ?? "retry failed"); }
    finally { setRetrying(false); }
  }

  const counts = tasks.reduce((acc: any, t: any) => {
    acc[t.status] = (acc[t.status] ?? 0) + 1; return acc;
  }, {} as Record<string, number>);
  const doneCount = (counts.COMPLETED ?? 0);
  const failedCount = (counts.FAILED ?? 0);
  const pct = tasks.length ? Math.round(((doneCount + failedCount) / tasks.length) * 100) : 0;
  const retryable = tasks.filter((t: any) =>
    ["FAILED", "CANCELLED", "QUEUED", "WAITING", "RUNNING"].includes(t.status)).length;

  return (
    <div className="p-6 max-w-[1240px] mx-auto space-y-5">
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <button onClick={back} className="text-[11px] font-mono text-dim hover:text-accent transition-colors">← mission ledger</button>
        <div className="flex gap-2">
          {retryable > 0 && !["QUEUED", "PLANNING", "RUNNING"].includes(m.status) && (
            <Btn variant="primary" onClick={retry} disabled={retrying}>
              {retrying ? "Requeuing…" : `Retry ${retryable} task${retryable > 1 ? "s" : ""}`}
            </Btn>
          )}
          {["QUEUED", "PLANNING", "RUNNING"].includes(m.status) && (
            <Btn variant="danger" onClick={cancel} disabled={cancelling}>
              {cancelling ? "Aborting…" : "Abort Mission"}
            </Btn>
          )}
        </div>
      </div>

      {/* Mission header */}
      <div className="glass rounded-xl p-5">
        <div className="flex items-center gap-3 flex-wrap">
          <span className="font-mono text-[11px] text-faint tabular">OP-{String(m.id).padStart(4, "0")}</span>
          <h1 className="text-lg font-semibold text-ink">{m.title}</h1>
          <Badge tone={missionTone(m.status)}>{m.status}</Badge>
        </div>
        <div className="text-[12px] font-mono text-dim mt-2">{m.instruction}</div>
        {tasks.length > 0 && (
          <div className="mt-4 space-y-1.5">
            <div className="flex items-center gap-3">
              <Progress value={pct} max={100}
                tone={m.status === "FAILED" ? "bad" : m.status === "COMPLETED" ? "ok" : "accent"}
                className="flex-1" />
              <span className="text-[10px] font-mono text-faint tabular shrink-0">
                {doneCount} done · {failedCount} failed · {pct}%
              </span>
            </div>
            <div className="flex gap-3 text-[9.5px] font-mono text-faint">
              {Object.entries(counts).map(([s, n]) => (
                <div key={s} style={{ color: statusMeta(s).color }}>{String(s)}: {String(n)}</div>
              ))}
            </div>
          </div>
        )}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        {/* Task execution graph */}
        <Panel title={`Execution Graph — ${tasks.length} tasks`} className="lg:col-span-2" pad={false}>
          <div className="p-4">
            <div className="space-y-0">
              {tasks.map((t: any, i: number) => {
                const depTasks = (t.depends_on ?? []).map((d: number) => tasks.find((x: any) => x.id === d));
                return (
                  <div key={t.id} className="relative pl-9 pb-4">
                    {i < tasks.length - 1 && <div className="absolute left-[13px] top-7 bottom-0 w-px bg-edge2" />}
                    <div className="absolute left-0 top-1.5">
                      <StatusDot status={t.status} size={11} />
                    </div>
                    <div className="glass rounded-lg p-3.5">
                      <div className="flex items-center justify-between gap-3 flex-wrap">
                        <div className="flex items-center gap-2 min-w-0">
                          <span className="font-mono text-[10px] text-faint tabular">#{t.id}</span>
                          <span className="text-[12.5px] font-semibold text-ink truncate">{t.title}</span>
                        </div>
                        <div className="flex items-center gap-2 shrink-0">
                          {t.depth > 0 && <Badge tone="violet">depth {t.depth}</Badge>}
                          <Badge tone={taskTone(t.status)}>{t.status}</Badge>
                        </div>
                      </div>
                      <div className="text-[10px] font-mono text-faint mt-1.5 flex flex-wrap gap-x-3">
                        <span>unit: <span className="text-accent">{t.agent_id}</span></span>
                        {depTasks.length > 0 && <span>after {depTasks.map((d: any) => `#${d?.id ?? "?"}`).join(", ")}</span>}
                        {t.steps > 0 && <span>{t.steps} steps</span>}
                        {t.tokens_used > 0 && <span>{(t.tokens_used / 1000).toFixed(1)}k tok</span>}
                      </div>
                      {t.description && t.status !== "COMPLETED" && (
                        <div className="text-[11px] text-dim mt-1.5 line-clamp-2">{t.description}</div>
                      )}
                      {t.result && (
                        <details className="mt-2">
                          <summary className="text-[10px] font-mono text-accent cursor-pointer hover:underline">▸ output ({(t.result ?? "").length} chars)</summary>
                          <div className="mt-2"><Markdown text={t.result} /></div>
                        </details>
                      )}
                      {t.structured_result && (
                        <details className="mt-2">
                          <summary className="text-[10px] font-mono text-violet cursor-pointer hover:underline">▸ structured payload</summary>
                          <pre className="mt-2 text-[10px] font-mono text-dim bg-black/30 rounded p-2 overflow-x-auto">
                            {JSON.stringify(t.structured_result, null, 2)}
                          </pre>
                        </details>
                      )}
                      {t.error && <div className="text-[11px] text-bad font-mono mt-1.5">⚠ {t.error}</div>}
                    </div>
                  </div>
                );
              })}
            </div>
            {actionErr && <div className="text-[11px] font-mono text-bad mt-2">{actionErr}</div>}
          </div>
        </Panel>

        {/* Final report + comms */}
        <div className="space-y-5">
          <Panel title="Final Report">
            {m.result_summary
              ? <Markdown text={m.result_summary} />
              : <div className="text-[12px] text-faint font-mono py-3 text-center">Awaiting consolidation…</div>}
          </Panel>
          <Panel title={`Agent Comms — ${messages.length}`} pad={false}>
            <div className="max-h-[320px] overflow-y-auto p-3 space-y-1.5">
              {messages.length === 0 && <div className="text-[11px] text-faint font-mono text-center py-4">No inter-agent traffic</div>}
              {messages.map((x: any) => (
                <div key={x.id} className="text-[10px] font-mono border-l-2 border-edge2 pl-2.5 py-1 hover:bg-white/[0.02] rounded-r">
                  <div className="flex items-center gap-2">
                    <span className="text-faint tabular">{x.created_at?.slice(11, 19)}</span>
                    <span className="text-accent">{x.from_agent}</span>
                    <span className="text-faint">→</span>
                    <span className="text-inkdim">{x.to_agent}</span>
                    <span className="text-faint ml-auto">[{x.kind}]</span>
                  </div>
                  <div className="text-dim truncate mt-0.5">{x.subject || x.body?.slice(0, 90)}</div>
                </div>
              ))}
            </div>
          </Panel>
        </div>
      </div>
    </div>
  );
}
