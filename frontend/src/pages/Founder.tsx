import { useEffect, useState } from "react";
import { api } from "../lib/api";
import {
  Badge, Btn, EmptyState, Input, Markdown, PageHeader, Panel,
  Select, Skeleton, Textarea, toast,
} from "../components/ui";

const NOTE_KINDS = ["goal", "preference", "decision", "project", "client", "instruction"];

function ApprovalCard({ a, onResolve }: { a: any; onResolve: (id: number, ok: boolean) => void }) {
  const [confirming, setConfirming] = useState<"approve" | "reject" | null>(null);
  const [busy, setBusy] = useState(false);

  async function go(ok: boolean) {
    setBusy(true);
    try { await onResolve(a.id, ok); }
    finally { setBusy(false); setConfirming(null); }
  }

  return (
    <div className="glass rounded-lg p-4 border-l-2 border-l-warn">
      <div className="flex items-center gap-2 flex-wrap">
        <Badge tone="warn">{a.kind}</Badge>
        <span className="text-[12.5px] font-semibold text-ink">{a.title}</span>
      </div>
      {a.detail && <div className="text-[11px] text-dim mt-1.5 whitespace-pre-wrap">{a.detail}</div>}
      {a.requested_by && <div className="text-[10px] font-mono text-faint mt-1">requested by {a.requested_by}</div>}
      <div className="flex items-center gap-2 mt-3">
        {confirming == null ? (
          <>
            <Btn variant="ok" className="!py-1.5" onClick={() => setConfirming("approve")}>Approve</Btn>
            <Btn variant="danger" className="!py-1.5" onClick={() => setConfirming("reject")}>Reject</Btn>
          </>
        ) : (
          <div className="flex items-center gap-2 w-full">
            <span className="text-[10.5px] font-mono text-warn">
              {confirming === "approve" ? "Confirm approval?" : "Confirm rejection?"}
            </span>
            <Btn variant={confirming === "approve" ? "ok" : "danger"} className="!py-1 !px-2.5 !text-[10px]"
              disabled={busy} onClick={() => go(confirming === "approve")}>
              {busy ? "…" : "YES, " + confirming.toUpperCase()}
            </Btn>
            <Btn variant="ghost" className="!py-1 !px-2.5 !text-[10px]" onClick={() => setConfirming(null)}>Cancel</Btn>
          </div>
        )}
      </div>
    </div>
  );
}

export default function Founder() {
  const [ctx, setCtx] = useState<any>(null);
  const [approvals, setApprovals] = useState<any[]>([]);
  const [kind, setKind] = useState("goal");
  const [subject, setSubject] = useState("");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [saving, setSaving] = useState(false);
  const [loaded, setLoaded] = useState(false);

  const load = () => {
    api.founderContext().then(c => { setCtx(c); setLoaded(true); }).catch(() => setLoaded(true));
    api.approvals().then(r => setApprovals(r.approvals)).catch(() => {});
  };
  useEffect(() => { load(); }, []);

  async function addNote() {
    if (!subject.trim() || !content.trim()) return;
    setSaving(true);
    try {
      await api.addFounderNote({ kind, subject_key: subject.trim(), title, content });
      setSubject(""); setTitle(""); setContent("");
      load();
      toast("ok", "Committed to Brain as founder-confirmed");
    } catch (e: any) { toast("err", e?.message ?? "failed to save note"); }
    finally { setSaving(false); }
  }

  async function resolve(id: number, approve: boolean) {
    try {
      await api.resolveApproval(id, approve);
      load();
      toast("ok", approve ? "Approval granted" : "Approval rejected");
    } catch (e: any) { toast("err", e?.message ?? "resolve failed"); }
  }

  const sections = ctx ? (Object.entries(ctx.context) as [string, any[]][]) : [];

  return (
    <div className="p-6 max-w-[1240px] mx-auto space-y-5">
      <PageHeader title="Founder Console"
        sub="goals · directives · approvals · organisational memory (founder-confirmed)" />

      {approvals.length > 0 && (
        <Panel title={`Pending Approvals — ${approvals.length}`} pad={false}>
          <div className="p-4 space-y-2.5">
            {approvals.map(a => <ApprovalCard key={a.id} a={a} onResolve={resolve} />)}
          </div>
        </Panel>
      )}

      <Panel title="Issue Directive to Memory">
        <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
          <Select value={kind} onChange={e => setKind(e.target.value)}>
            {NOTE_KINDS.map(k => <option key={k} value={k}>{k.toUpperCase()}</option>)}
          </Select>
          <Input value={subject} onChange={e => setSubject(e.target.value)} placeholder="subject key (e.g. primary-business)" />
          <Input value={title} onChange={e => setTitle(e.target.value)} placeholder="title (optional)" />
          <Btn variant="solid" onClick={addNote} disabled={saving || !subject.trim() || !content.trim()}>
            {saving ? "Committing…" : "Commit to Brain"}
          </Btn>
        </div>
        <Textarea value={content} onChange={e => setContent(e.target.value)} rows={3}
          placeholder="Directive content — goals, preferences, standing instructions…"
          className="mt-3" />
      </Panel>

      {!loaded ? (
        <Skeleton lines={6} className="h-48" />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          {sections.map(([k, items]: [string, any[]]) => (
            <Panel key={k} title={k.toUpperCase()} pad={false}>
              <div className="p-3 space-y-2 max-h-[320px] overflow-y-auto">
                {items.length === 0 && <EmptyState title="none recorded" />}
                {items.map((r: any) => (
                  <div key={r.id} className="glass rounded-lg p-3.5">
                    <div className="flex items-start justify-between gap-2">
                      <div className="text-[12.5px] font-semibold text-ink">{r.title || r.subject_key}</div>
                      <button onClick={async () => {
                        if (!confirm("Delete this founder note?")) return;
                        try { await api.deleteFounderNote(r.id); load(); toast("ok", "Note deleted"); }
                        catch (e: any) { toast("err", e?.message ?? "delete failed"); }
                      }} aria-label="delete note"
                        className="text-faint hover:text-bad text-[11px] transition-colors">✕</button>
                    </div>
                    <Markdown text={r.content} />
                    <div className="text-[9px] font-mono text-faint mt-1.5">{r.created_at?.slice(0, 10)}</div>
                  </div>
                ))}
              </div>
            </Panel>
          ))}
        </div>
      )}
    </div>
  );
}
