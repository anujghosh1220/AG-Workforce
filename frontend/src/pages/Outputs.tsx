import { useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import {
  Badge, Chip, EmptyState, ErrorState, Input, Markdown, PageHeader, Panel,
  Skeleton, toast,
} from "../components/ui";

const KIND_TONE: Record<string, "cyan" | "violet" | "ok" | "warn" | "dim"> = {
  report: "violet", "email-draft": "cyan", proposal: "cyan",
  output: "dim", draft: "warn",
};

function extOf(name: string) {
  const m = name.match(/\.([a-z0-9]+)$/i);
  return m ? m[1].toLowerCase() : "";
}
function FileGlyph({ name }: { name: string }) {
  const ext = extOf(name);
  const label = ext ? ext.slice(0, 4).toUpperCase() : "FILE";
  return (
    <span className="w-9 h-9 rounded-md bg-white/[0.04] border border-edge flex items-center justify-center font-mono text-[9px] font-bold text-dim shrink-0">
      {label}
    </span>
  );
}

export default function Outputs() {
  const [docs, setDocs] = useState<any[]>([]);
  const [files, setFiles] = useState<any[]>([]);
  const [sel, setSel] = useState<any>(null);
  const [tab, setTab] = useState<"documents" | "files">("documents");
  const [q, setQ] = useState("");
  const [loadErr, setLoadErr] = useState("");
  const [loading, setLoading] = useState(true);

  const load = () => {
    api.outputs().then(r => { setDocs(r.documents); setFiles(r.files); setLoadErr(""); })
      .catch(e => setLoadErr(e?.message ?? "failed to load"))
      .finally(() => setLoading(false));
  };
  useEffect(() => { load(); }, []);
  useEffect(() => {
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, []);

  const BINARY_EXT = new Set(["png","jpg","jpeg","gif","webp","pdf","zip","gz","exe","dll","bin","sqlite","db","woff","woff2"]);
  async function openFile(name: string) {
    const ext = extOf(name);
    if (BINARY_EXT.has(ext)) {
      const f = files.find(x => x.name === name);
      setSel({ title: name, kind: "file", binary: true, ext,
               size: f?.size, created_at: f?.modified });
      return;
    }
    try {
      const text = await api.outputFile(name);
      setSel({ title: name, kind: "file", content: text, source_agent: "filesystem",
               created_at: files.find(f => f.name === name)?.modified });
    } catch { toast("err", "file may have been removed"); }
  }

  const ql = q.trim().toLowerCase();
  const shownDocs = useMemo(() => docs.filter(d =>
    !ql || (d.title ?? "").toLowerCase().includes(ql) || (d.source_agent ?? "").includes(ql) || (d.kind ?? "").includes(ql)
  ), [docs, ql]);
  const shownFiles = useMemo(() => files.filter(f => !ql || f.name.toLowerCase().includes(ql)), [files, ql]);

  return (
    <div className="p-6 max-w-[1360px] mx-auto space-y-5">
      <PageHeader
        title="Outputs — Generated Artifacts"
        sub="reports · drafts · documents produced by the organisation — nothing is sent or published externally"
        right={<Input value={q} onChange={e => setQ(e.target.value)} placeholder="search outputs…" className="!w-56" />}
      />

      <div className="flex gap-2 items-center">
        <Chip active={tab === "documents"} onClick={() => setTab("documents")}>Documents ({docs.length})</Chip>
        <Chip active={tab === "files"} onClick={() => setTab("files")}>Files ({files.length})</Chip>
      </div>

      {loadErr && !loading ? (
        <Panel><ErrorState message={loadErr} onRetry={load} /></Panel>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-5 gap-5">
          <Panel title={tab === "documents" ? "Documents" : "Files"} className="lg:col-span-2" pad={false}>
            <div className="p-3 space-y-1.5 max-h-[640px] overflow-y-auto">
              {loading ? (
                <Skeleton lines={6} />
              ) : tab === "documents" ? (
                shownDocs.map(d => (
                  <button key={d.id} onClick={() => setSel(d)}
                    className={`w-full text-left glass glass-hover rounded-lg p-2.5 transition-colors ${sel?.id === d.id ? "!border-accent/40" : ""}`}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11.5px] font-semibold text-ink truncate">{d.title}</span>
                      <Badge tone={KIND_TONE[d.kind] ?? "dim"}>{d.kind}</Badge>
                    </div>
                    <div className="text-[10px] font-mono text-faint mt-1 flex items-center gap-2">
                      <span>{d.source_agent || "founder"}</span><span>·</span>
                      <span>{d.created_at?.slice(0, 10)}</span>
                      {d.mission_id && <><span>·</span><span>mission #{d.mission_id}</span></>}
                    </div>
                  </button>
                ))
              ) : (
                shownFiles.map(f => (
                  <button key={f.name} onClick={() => openFile(f.name)}
                    className={`w-full text-left glass glass-hover rounded-lg p-2.5 transition-colors flex items-center gap-3 ${sel?.title === f.name ? "!border-accent/40" : ""}`}>
                    <FileGlyph name={f.name} />
                    <div className="min-w-0 flex-1">
                      <div className="text-[11.5px] font-semibold text-ink truncate font-mono">{f.name}</div>
                      <div className="text-[10px] font-mono text-faint mt-0.5">{f.modified?.slice(0, 16).replace("T", " ")}</div>
                    </div>
                    <span className="text-[9px] font-mono text-faint tabular">{(f.size / 1024).toFixed(1)} KB</span>
                  </button>
                ))
              )}
              {!loading && ((tab === "documents" && shownDocs.length === 0) || (tab === "files" && shownFiles.length === 0)) && (
                <EmptyState
                  title={ql ? "No matches" : tab === "documents" ? "No documents yet" : "No files yet"}
                  hint={tab === "documents"
                    ? "Agents produce documents via save_output during missions."
                    : "No files in the outputs directory yet."} />
              )}
            </div>
          </Panel>

          <Panel title={sel ? sel.title : "Inspector"} className="lg:col-span-3">
            {sel ? (
              <div className="space-y-4">
                <div className="flex items-center gap-2 flex-wrap">
                  {sel.kind && <Badge tone={KIND_TONE[sel.kind] ?? "dim"}>{sel.kind}</Badge>}
                  {sel.classification && <Badge tone="cyan">{sel.classification}</Badge>}
                  {sel.source_agent && <span className="text-[10px] font-mono text-faint">by {sel.source_agent}</span>}
                  {sel.created_at && <span className="text-[10px] font-mono text-faint ml-auto tabular">{sel.created_at?.slice(0, 19).replace("T", " ")}</span>}
                </div>
                {sel.content && sel.content.length >= 2000 && (
                  <div className="text-[10px] font-mono text-amber-400/80 border border-amber-500/20 rounded-md px-2.5 py-1.5">
                    preview truncated — full document is stored on disk / in Brain
                  </div>
                )}
                {sel.binary ? (
                  <EmptyState title={`${sel.ext.toUpperCase()} file — binary`}
                    hint={`This is a ${sel.ext.toUpperCase()} artifact (${((sel.size ?? 0) / 1024).toFixed(1)} KB). Binary files are not previewed; retrieve them from the outputs directory on disk.`} />
                ) : (
                  <Markdown text={sel.content ?? ""} />
                )}
                {sel.source_ref && (
                  <div className="text-[10px] font-mono text-faint border-t border-edge pt-3">
                    provenance: {sel.source_ref}{sel.mission_id ? ` · mission #${sel.mission_id}` : ""}
                  </div>
                )}
              </div>
            ) : (
              <EmptyState title="Select a document or file"
                hint="Preview generated artifacts, reports and drafts here." />
            )}
          </Panel>
        </div>
      )}
    </div>
  );
}
