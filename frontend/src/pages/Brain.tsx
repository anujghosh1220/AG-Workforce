import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import {
  Badge, Btn, Chip, EmptyState, Input, Markdown, PageHeader,
  Panel, Skeleton, Textarea, toast,
} from "../components/ui";

/* Trust levels must remain visually unmistakable — distinct hues per class. */
const CLASS_META: Record<string, { tone: "ok" | "cyan" | "violet" | "warn" | "dim" | "bad" | "info"; hint: string }> = {
  CONFIRMED:      { tone: "ok",     hint: "founder-verified" },
  OBSERVED:       { tone: "cyan",   hint: "directly witnessed" },
  REPORTED:       { tone: "dim",    hint: "agent-reported, unverified" },
  INFERRED:       { tone: "violet", hint: "reasoned, not observed" },
  RECOMMENDED:    { tone: "warn",   hint: "suggested course of action" },
  EXTERNAL_SOURCE:{ tone: "info",   hint: "from external content" },
};

const KINDS = ["", "fact", "preference", "instruction", "decision", "project",
  "entity", "observation", "lesson", "procedure", "goal", "research",
  "prospect", "competitor", "opportunity", "report", "financial", "client"];

const REL_TONE: Record<string, string> = {
  related: "dim", part_of: "cyan", affects: "warn", implements: "violet",
  learned_from: "ok", supports: "cyan", contradicts: "bad", about: "dim",
  works_at: "cyan", competitor_of: "bad",
};

export default function Brain() {
  const [records, setRecords] = useState<any[]>([]);
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("");
  const [mode, setMode] = useState<"hybrid" | "keyword" | "semantic">("hybrid");
  const [showArchived, setShowArchived] = useState(false);
  const [pending, setPending] = useState<any[]>([]);
  const [sel, setSel] = useState<any>(null);
  const [related, setRelated] = useState<any[]>([]);
  const [recalls, setRecalls] = useState<any[]>([]);
  const [stats, setStats] = useState<any>(null);
  const [editing, setEditing] = useState(false);
  const [editContent, setEditContent] = useState("");
  const [tab, setTab] = useState<"memory" | "relations" | "recalls">("memory");
  const [loaded, setLoaded] = useState(false);

  const load = () => {
    api.brainRecords(q, kind, mode, showArchived).then(r => { setRecords(r.records); setLoaded(true); }).catch(() => setLoaded(true));
    api.brainPending().then(r => setPending(r.records)).catch(() => {});
    api.brainStats().then(setStats).catch(() => {});
  };
  const didMount = useRef(false);
  useEffect(() => {
    if (!didMount.current) { didMount.current = true; load(); return; }
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [kind, mode, showArchived]);
  useEffect(() => {
    const t = setTimeout(() => {
      if (q) api.brainSearch(q, mode, kind).then(r => setRecords(r.records)).catch(() => {});
      else load();
    }, 350);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q]);

  useEffect(() => {
    if (sel) {
      api.brainRelated(sel.id).then(r => setRelated(r.related)).catch(() => setRelated([]));
    } else setRelated([]);
  }, [sel?.id]);

  useEffect(() => {
    if (tab === "recalls") api.brainRecalls().then(r => setRecalls(r.recalls)).catch(() => {});
  }, [tab, sel?.id]);

  async function act(fn: () => Promise<any>, okMsg?: string) {
    try {
      await fn();
      load();
      if (okMsg) toast("ok", okMsg);
      if (sel) {
        const fresh = await api.brainRecord(sel.id).catch(() => null);
        const r = fresh?.record ?? fresh;
        if (r?.id) setSel(r);
      }
    } catch (e: any) {
      toast("err", e?.message ?? "action failed");
    }
  }

  function selectRecord(r: any) {
    setSel(r); setEditing(false); setTab("memory");
    api.brainRecord(r.id).then(full => { if (full?.record ?? full?.id) setSel(full.record ?? full); })
      .catch(() => {});
  }

  async function jumpTo(id: number) {
    try {
      const full = await api.brainRecord(id);
      const r = full?.record ?? full;
      if (r?.id) selectRecord(r);
    } catch { /* record may have been deleted */ }
  }

  return (
    <div className="p-6 max-w-[1440px] mx-auto space-y-5">
      <PageHeader
        title="Cortex — Shared Brain"
        sub={stats
          ? `${stats.total} memories · ${stats.links} relations · ${stats.embeddings?.embedded ?? 0} embedded`
          : "loading…"}
        right={
          <div className="flex items-center gap-2 flex-wrap">
            {stats?.embeddings && !stats.embeddings.available && (
              <Badge tone="warn">embedding offline · keyword mode</Badge>
            )}
            <div className="flex rounded-md border border-edge overflow-hidden">
              {(["hybrid", "semantic", "keyword"] as const).map(m => (
                <button key={m} onClick={() => setMode(m)}
                  className={`px-3 py-1.5 text-[10px] font-mono uppercase transition-colors ${mode === m ? "bg-accent/15 text-accent" : "text-dim hover:text-inkdim"}`}>
                  {m}
                </button>
              ))}
            </div>
            <Input value={q} onChange={e => setQ(e.target.value)} placeholder="semantic + keyword search…" className="!w-72" />
          </div>
        }
      />

      {pending.length > 0 && (
        <Panel title={`Awaiting Founder Confirmation — ${pending.length}`}>
          <div className="space-y-2">
            {pending.map(r => (
              <div key={r.id} className="glass rounded-lg p-3.5 flex items-start justify-between gap-4">
                <div className="min-w-0">
                  <div className="text-[12.5px] font-semibold text-ink">{r.title || r.subject_key}</div>
                  <div className="text-[11px] text-dim mt-1 line-clamp-2">{r.content}</div>
                  <div className="text-[10px] font-mono text-faint mt-1.5">by {r.source_agent} · {r.classification} · conf {(r.confidence * 100).toFixed(0)}%</div>
                </div>
                <Btn variant="ok" className="shrink-0" onClick={() => act(() => api.brainConfirm(r.id), "Memory confirmed")}>Confirm</Btn>
              </div>
            ))}
          </div>
        </Panel>
      )}

      <div className="flex gap-2 flex-wrap items-center">
        {KINDS.map(k => (
          <Chip key={k} active={kind === k} onClick={() => setKind(k)}>{k || "ALL"}</Chip>
        ))}
        <label className="ml-auto flex items-center gap-2 text-[10px] font-mono text-dim cursor-pointer">
          <input type="checkbox" checked={showArchived} onChange={e => setShowArchived(e.target.checked)} className="accent-cyan-400" />
          SHOW ARCHIVED
        </label>
      </div>

      {/* Trust legend — always visible so provenance is never ambiguous */}
      <div className="flex flex-wrap gap-x-4 gap-y-1.5 text-[9.5px] font-mono">
        {Object.entries(CLASS_META).map(([cls, m]) => (
          <span key={cls} className="flex items-center gap-1.5 text-faint" title={m.hint}>
            <Badge tone={m.tone}>{cls}</Badge>
            <span className="hidden xl:inline">{m.hint}</span>
          </span>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-5">
        <Panel title="Memories" className="lg:col-span-2" pad={false}>
          <div className="p-3 space-y-1.5 max-h-[640px] overflow-y-auto">
            {!loaded ? (
              <Skeleton lines={6} />
            ) : records.map(r => (
              <button key={r.id} onClick={() => selectRecord(r)}
                className={`w-full text-left glass glass-hover rounded-lg p-2.5 transition-colors ${sel?.id === r.id ? "!border-accent/40" : ""} ${r.archived ? "opacity-50" : ""}`}>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11.5px] font-semibold text-ink truncate">{r.title || r.subject_key}</span>
                  <div className="flex gap-1 shrink-0">
                    {r.score > 0 && <span className="text-[9px] font-mono text-accent tabular">{(r.score * 100).toFixed(0)}%</span>}
                    {r.verified && <Badge tone="ok">✓</Badge>}
                    <Badge tone={CLASS_META[r.classification]?.tone ?? "dim"}>{r.classification}</Badge>
                  </div>
                </div>
                <div className="text-[10px] font-mono text-faint mt-1 flex items-center gap-2">
                  <span>{r.kind}</span><span>·</span><span>{r.source_agent || "founder"}</span>
                  <span className="ml-auto flex items-center gap-1.5">
                    <span className="inline-block w-10 h-1 rounded bg-white/10 overflow-hidden">
                      <span className="block h-full bg-accent/70" style={{ width: `${r.confidence * 100}%` }} />
                    </span>
                    <span className="tabular">{(r.confidence * 100).toFixed(0)}%</span>
                  </span>
                </div>
              </button>
            ))}
            {loaded && records.length === 0 && (
              <EmptyState title="No memories match" hint="Adjust search, kind or trust filters." />
            )}
          </div>
        </Panel>

        <div className="lg:col-span-3 space-y-5">
          <Panel title={sel ? `Memory #${sel.id}` : "Inspector"}
                right={sel && (
                  <div className="flex gap-1.5">
                    {!sel.verified && (
                      <Btn variant="ok" className="!py-1 !px-2 !text-[9.5px]"
                        onClick={() => act(() => api.brainVerify(sel.id), "Memory verified")}>Verify</Btn>
                    )}
                    <Btn variant="primary" className="!py-1 !px-2 !text-[9.5px]"
                      onClick={() => { setEditing(!editing); setEditContent(sel.content); }}>Edit</Btn>
                    <Btn variant="ghost" className="!py-1 !px-2 !text-[9.5px]"
                      onClick={() => act(() => api.brainArchive(sel.id, !sel.archived), sel.archived ? "Unarchived" : "Archived")}>{sel.archived ? "Unarchive" : "Archive"}</Btn>
                    <Btn variant="danger" className="!py-1 !px-2 !text-[9.5px]"
                      onClick={() => { if (confirm(`Delete memory #${sel.id}?`)) act(() => api.brainDelete(sel.id).then(() => setSel(null)), "Memory deleted"); }}>Delete</Btn>
                  </div>
                )}>
            {sel ? (
              <div className="space-y-4">
                <div className="flex gap-1.5 border-b border-edge pb-2.5">
                  {(["memory", "relations", "recalls"] as const).map(t => (
                    <Chip key={t} active={tab === t} onClick={() => setTab(t)}>
                      {t === "relations" ? `Relations (${related.length})` : t}
                    </Chip>
                  ))}
                </div>

                {tab === "memory" && (
                  <>
                    <div>
                      <div className="flex items-center gap-2 mb-2 flex-wrap">
                        <Badge tone={CLASS_META[sel.classification]?.tone ?? "dim"}>{sel.classification}</Badge>
                        <Badge>{sel.kind}</Badge>
                        {sel.verified && <Badge tone="ok">VERIFIED</Badge>}
                        {sel.archived && <Badge tone="dim">ARCHIVED</Badge>}
                        {sel.pending_approval && <Badge tone="warn">PENDING</Badge>}
                        {sel.has_embedding && <Badge tone="cyan">EMBEDDED</Badge>}
                        {CLASS_META[sel.classification] && (
                          <span className="text-[10px] font-mono text-faint">— {CLASS_META[sel.classification].hint}</span>
                        )}
                      </div>
                      <div className="text-[15px] font-semibold text-ink">{sel.title || sel.subject_key}</div>
                    </div>
                    {editing ? (
                      <div>
                        <Textarea value={editContent} onChange={e => setEditContent(e.target.value)} rows={8}
                          className="!bg-black/30" />
                        <div className="flex gap-2 mt-2">
                          <Btn variant="solid" onClick={() => act(async () => {
                            await api.brainUpdate(sel.id, { content: editContent });
                            setEditing(false);
                          }, "Memory updated")}>Save</Btn>
                          <Btn variant="ghost" onClick={() => setEditing(false)}>Cancel</Btn>
                        </div>
                      </div>
                    ) : (
                      <Markdown text={sel.content} />
                    )}
                    <div className="grid grid-cols-2 gap-3 text-[10px] font-mono">
                      <div className="glass rounded-lg p-3">
                        <div className="text-faint mb-1.5 tracking-wider">PROVENANCE</div>
                        <div className="text-dim space-y-1">
                          <div>source: {sel.source_agent || "founder"}</div>
                          <div>ref: {sel.source_ref || "—"}</div>
                          <div>confidence: {(sel.confidence * 100).toFixed(0)}%</div>
                          <div>mission: {sel.mission_id ?? "—"}</div>
                        </div>
                      </div>
                      <div className="glass rounded-lg p-3">
                        <div className="text-faint mb-1.5 tracking-wider">LIFECYCLE</div>
                        <div className="text-dim space-y-1">
                          <div>created: {sel.created_at?.slice(0, 19).replace("T", " ")}</div>
                          <div>updated: {sel.updated_at?.slice(0, 19).replace("T", " ") || "—"}</div>
                          <div>subject: {sel.subject_key}</div>
                          {sel.superseded_by && <div className="text-warn">superseded by #{sel.superseded_by}</div>}
                        </div>
                      </div>
                    </div>
                  </>
                )}

                {tab === "relations" && (
                  <div className="space-y-2">
                    {related.length === 0 && <EmptyState title="No relationships recorded" />}
                    {related.map((x: any) => (
                      <button key={x.link_id} onClick={() => jumpTo(x.record.id)}
                        className="w-full glass glass-hover rounded-lg p-3 text-left flex items-center gap-3">
                        <Badge tone={REL_TONE[x.relation] as any ?? "dim"}>{x.relation}</Badge>
                        <span className="text-[10px] font-mono text-faint">{x.direction === "out" ? "→" : "←"}</span>
                        <div className="min-w-0 flex-1">
                          <div className="text-[12px] font-semibold text-ink truncate">{x.record.title || x.record.subject_key}</div>
                          <div className="text-[10px] font-mono text-faint">{x.record.kind} · {x.record.classification}{x.record.verified ? " · ✓" : ""}</div>
                        </div>
                      </button>
                    ))}
                  </div>
                )}

                {tab === "recalls" && (
                  <div className="space-y-1.5 max-h-[400px] overflow-y-auto">
                    {recalls.filter(rc => rc.record_id === sel.id).length === 0 && (
                      <EmptyState title="Not yet recalled"
                        hint="This memory has not been recalled into any agent context yet." />
                    )}
                    {recalls.filter(rc => rc.record_id === sel.id).map(rc => (
                      <div key={rc.id} className="glass rounded-lg p-2.5 text-[10px] font-mono">
                        <span className="text-faint">{rc.created_at?.slice(0, 19).replace("T", " ")}</span>{" "}
                        <span className="text-accent">{rc.agent_id}</span>
                        <span className="text-dim"> · task #{rc.task_id ?? "—"} · score {rc.score}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              <EmptyState title="Select a memory"
                hint="Inspect provenance, relations and lifecycle of any Cortex record." />
            )}
          </Panel>
        </div>
      </div>
    </div>
  );
}
