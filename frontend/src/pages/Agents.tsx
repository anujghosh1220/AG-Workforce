import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { useOrg } from "../store";
import {
  AgentAvatar, Badge, Btn, Chip, EmptyState, ErrorState, Input, Markdown,
  PageHeader, Panel, Skeleton, StatusDot, Textarea, statusMeta,
  missionTone, fmtTime, toast,
} from "../components/ui";

const ALL_TOOLS = ["brain_search", "brain_write", "web_search", "fetch_url",
  "csv_parse", "calculate", "create_task", "send_agent_message", "read_inbox",
  "moderate_thread", "submit_result", "save_output", "get_mission_context"];

const EMPTY_FORM = {
  id: "", name: "", division: "Custom", role: "",
  system_prompt: "", tools: ["brain_search", "brain_write", "submit_result"],
  can_delegate_to: [] as string[], model_name: "", temperature: 0.4, max_tokens: 2048,
};

export function AgentsList({ goAgent }: { goAgent: (id: string) => void }) {
  const agents = useOrg(s => s.agents);
  const refreshAgents = useOrg(s => s.refreshAgents);
  const [q, setQ] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState<any>({ ...EMPTY_FORM });
  const [formErr, setFormErr] = useState("");
  const [saving, setSaving] = useState(false);
  const [loaded, setLoaded] = useState(false);
  useEffect(() => { refreshAgents().finally(() => setLoaded(true)); }, []);

  const filtered = agents.filter(a =>
    !q || (a.name ?? "").toLowerCase().includes(q.toLowerCase())
      || (a.division ?? "").toLowerCase().includes(q.toLowerCase())
      || a.id.includes(q.toLowerCase()));

  function toggleTool(t: string) {
    setForm((f: any) => ({
      ...f,
      tools: f.tools.includes(t) ? f.tools.filter((x: string) => x !== t) : [...f.tools, t],
    }));
  }
  function toggleDelegate(t: string) {
    setForm((f: any) => ({
      ...f,
      can_delegate_to: f.can_delegate_to.includes(t)
        ? f.can_delegate_to.filter((x: string) => x !== t) : [...f.can_delegate_to, t],
    }));
  }

  async function register() {
    setSaving(true); setFormErr("");
    try {
      await api.createAgent({
        ...form,
        id: form.id.trim(), name: form.name.trim(),
        system_prompt: form.system_prompt.trim(),
        model_provider: "", model_name: form.model_name || "",
        memory_kinds: ["*"], enabled: true,
        temperature: Number.isFinite(form.temperature) ? form.temperature : 0.4,
        max_tokens: Number.isFinite(form.max_tokens) ? form.max_tokens : 2048,
      });
      setShowForm(false);
      setForm({ ...EMPTY_FORM, tools: [...EMPTY_FORM.tools], can_delegate_to: [] });
      refreshAgents();
      toast("ok", `Unit '${form.name}' registered`);
    } catch (e: any) {
      setFormErr(e.message);
    } finally { setSaving(false); }
  }

  return (
    <div className="p-6 max-w-[1240px] mx-auto space-y-5">
      <PageHeader
        title="Workforce Registry"
        sub={`${agents.length} units registered · click a unit for full profile`}
        right={
          <div className="flex items-center gap-2">
            <Input value={q} onChange={e => setQ(e.target.value)} placeholder="filter units…" className="!w-52" />
            <Btn variant="primary" onClick={() => setShowForm(!showForm)}>
              {showForm ? "Close" : "+ Register Unit"}
            </Btn>
          </div>
        }
      />

      {showForm && (
        <Panel title="Register Custom Unit (slots 16+)">
          <div className="grid grid-cols-2 gap-3">
            <Input value={form.id} onChange={e => setForm({ ...form, id: e.target.value })}
              placeholder="id (snake_case, e.g. data_analyst)" />
            <Input value={form.name} onChange={e => setForm({ ...form, name: e.target.value })}
              placeholder="display name" />
            <Input value={form.division} onChange={e => setForm({ ...form, division: e.target.value })}
              placeholder="division" />
            <Input value={form.role} onChange={e => setForm({ ...form, role: e.target.value })}
              placeholder="role (one line)" />
            <Input value={form.model_name} onChange={e => setForm({ ...form, model_name: e.target.value })}
              placeholder="model (blank = default)" />
            <div className="flex gap-3 items-center">
              <span className="text-[10px] font-mono text-faint">TEMP</span>
              <Input type="number" step="0.1" min="0" max="2" className="!w-20"
                value={Number.isFinite(form.temperature) ? form.temperature : ""}
                onChange={e => setForm({ ...form, temperature: e.target.value === "" ? NaN : parseFloat(e.target.value) })} />
              <span className="text-[10px] font-mono text-faint">MAX TOK</span>
              <Input type="number" className="!w-24"
                value={Number.isFinite(form.max_tokens) ? form.max_tokens : ""}
                onChange={e => setForm({ ...form, max_tokens: e.target.value === "" ? NaN : parseInt(e.target.value) })} />
            </div>
          </div>
          <Textarea value={form.system_prompt} onChange={e => setForm({ ...form, system_prompt: e.target.value })} rows={4}
            placeholder="System prompt — define the specialist role, rules and behaviour…"
            className="mt-3 !resize-none" />
          <div className="mt-3">
            <div className="text-[10px] font-mono text-faint mb-1.5">TOOL PERMISSIONS</div>
            <div className="flex flex-wrap gap-1.5">
              {ALL_TOOLS.map(t => (
                <Chip key={t} active={form.tools.includes(t)} onClick={() => toggleTool(t)}>{t}</Chip>
              ))}
            </div>
          </div>
          <div className="mt-3">
            <div className="text-[10px] font-mono text-faint mb-1.5">CAN DELEGATE TO</div>
            <div className="flex flex-wrap gap-1.5">
              {agents.filter(a => a.id !== form.id.trim()).map(a => (
                <Chip key={a.id} active={form.can_delegate_to.includes(a.id)} onClick={() => toggleDelegate(a.id)}>
                  {a.id}
                </Chip>
              ))}
            </div>
          </div>
          {formErr && <div className="text-bad text-[11px] font-mono mt-2">{formErr}</div>}
          <Btn variant="solid" className="mt-4" onClick={register}
            disabled={saving || !form.id.trim() || !form.name.trim() || form.system_prompt.trim().length < 20 || !form.tools.includes("submit_result")}>
            {saving ? "Registering…" : "Register Unit"}
          </Btn>
        </Panel>
      )}

      {!loaded ? (
        <div className="grid grid-cols-2 lg:grid-cols-3 gap-3">
          {Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} lines={3} className="h-28" />)}
        </div>
      ) : filtered.length === 0 ? (
        <Panel><EmptyState title="No units match" hint={q ? "Try a different filter." : "The workforce registry is empty."} /></Panel>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {filtered.map(a => {
            const m = statusMeta(a.enabled ? a.status : "PAUSED");
            const stats = a.stats ?? {};
            return (
              <button key={a.id} onClick={() => goAgent(a.id)}
                className="glass glass-hover rounded-xl p-4 text-left flex flex-col gap-3 group">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-3 min-w-0">
                    <AgentAvatar id={a.id} name={a.name} size={42} ring={m.active} />
                    <div className="min-w-0">
                      <div className="text-[14px] font-semibold text-ink truncate group-hover:text-white transition-colors">{a.name}</div>
                      <div className="text-[9.5px] font-mono uppercase tracking-[0.14em] text-faint truncate">{a.division}</div>
                    </div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <Badge tone={a.enabled ? "cyan" : "dim"}>{a.enabled ? "ENABLED" : "PAUSED"}</Badge>
                  </div>
                </div>
                <p className="text-[11.5px] text-dim leading-relaxed line-clamp-2 min-h-[32px]">{a.role}</p>
                <div className="flex items-center justify-between border-t hairline pt-2.5">
                  <div className="flex items-center gap-1.5">
                    <StatusDot status={a.enabled ? a.status : "PAUSED"} size={7} />
                    <span className="text-[10px] font-mono tracking-wider" style={{ color: m.color }}>{m.label}</span>
                  </div>
                  <div className="flex items-center gap-2 text-[9.5px] font-mono text-faint">
                    {a.current_task_id && <span className="text-accent">task #{a.current_task_id}</span>}
                    <span>{stats.tasks_completed ?? 0} done</span>
                    {(stats.tokens_total ?? 0) > 0 && <span>{(stats.tokens_total / 1000).toFixed(1)}k tok</span>}
                  </div>
                </div>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

export function AgentProfile({ id, back }: { id: string; back: () => void }) {
  const [data, setData] = useState<any>(null);
  const [loadErr, setLoadErr] = useState("");
  const [assignText, setAssignText] = useState("");
  const [assignBusy, setAssignBusy] = useState(false);
  const [assignedMission, setAssignedMission] = useState<number | null>(null);
  const refreshAgents = useOrg(s => s.refreshAgents);

  const load = () => api.agent(id).then(d => { setData(d); setLoadErr(""); })
    .catch(e => setLoadErr(e?.message ?? "failed to load"));
  useEffect(() => { setData(null); setLoadErr(""); load(); }, [id]);

  async function toggle() {
    if (!data) return;
    try {
      if (data.agent.enabled) await api.disableAgent(id); else await api.enableAgent(id);
      await load(); refreshAgents();
      toast("ok", data.agent.enabled ? "Unit suspended" : "Unit activated");
    } catch (e: any) { toast("err", e?.message ?? "toggle failed"); }
  }

  async function assign() {
    if (!assignText.trim()) return;
    setAssignBusy(true);
    try {
      const r: any = await api.assignAgent(id, assignText.trim());
      setAssignText("");
      setAssignedMission(r?.mission_id ?? null);
      toast("ok", `Dispatched as mission #${r?.mission_id ?? "?"}`);
    }
    catch (e: any) { toast("err", e?.message ?? "assignment failed"); }
    finally { setAssignBusy(false); }
  }

  async function remove() {
    if (!confirm(`Permanently remove custom unit '${id}'?`)) return;
    try { await api.deleteAgent(id); back(); refreshAgents(); toast("ok", "Unit removed"); }
    catch (e: any) { toast("err", e.message); }
  }

  if (loadErr) return (
    <div className="p-6 max-w-[1100px] mx-auto">
      <button onClick={back} className="text-[11px] font-mono text-dim hover:text-accent">← back to registry</button>
      <Panel className="mt-4"><ErrorState message={`Failed to load unit: ${loadErr}`} onRetry={load} /></Panel>
    </div>
  );
  if (!data) return (
    <div className="p-6 max-w-[1100px] mx-auto space-y-5">
      <Skeleton lines={2} className="h-10" />
      <Skeleton lines={8} className="h-64" />
    </div>
  );
  const a = data.agent;
  const m = statusMeta(a.enabled ? a.status : "PAUSED");

  return (
    <div className="p-6 max-w-[1100px] mx-auto space-y-5">
      <button onClick={back} className="text-[11px] font-mono text-dim hover:text-accent transition-colors">← back to registry</button>

      {/* Identity header */}
      <div className="glass rounded-xl p-5 flex items-start justify-between gap-4 flex-wrap">
        <div className="flex items-center gap-4 min-w-0">
          <AgentAvatar id={a.id} name={a.name} size={56} ring={m.active} />
          <div className="min-w-0">
            <div className="flex items-center gap-2.5 flex-wrap">
              <h1 className="text-xl font-semibold text-ink">{a.name}</h1>
              <Badge tone={a.enabled ? "cyan" : "dim"}>{a.status}</Badge>
              {a.custom && <Badge tone="violet">CUSTOM</Badge>}
            </div>
            <div className="text-[10.5px] font-mono text-faint mt-1.5 uppercase tracking-wider">
              {a.id} · {a.division} · model: {a.model_name || "default"}
            </div>
            <div className="text-[11.5px] text-dim mt-1 clamp-1 max-w-xl">{a.role}</div>
          </div>
        </div>
        <div className="flex gap-2">
          {a.custom && (
            <Btn variant="danger" onClick={remove}>Delete Unit</Btn>
          )}
          <Btn variant={a.enabled ? "danger" : "ok"} onClick={toggle}>
            {a.enabled ? "Suspend Unit" : "Activate Unit"}
          </Btn>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <Panel title="Directive" className="lg:col-span-2">
          <Markdown text={a.system_prompt} />
        </Panel>
        <div className="space-y-5">
          <Panel title="Capabilities">
            <div className="flex flex-wrap gap-1.5">
              {(a.tools ?? []).map((t: string) => <Badge key={t} tone="cyan">{t}</Badge>)}
            </div>
            <div className="mt-3">
              <div className="text-[10px] font-mono text-faint mb-1">CAN DELEGATE TO</div>
              <div className="flex flex-wrap gap-1.5">
                {(a.can_delegate_to ?? []).length === 0 && <span className="text-[11px] text-dim">none — leaf agent</span>}
                {(a.can_delegate_to ?? []).map((t: string) => <Badge key={t}>{t}</Badge>)}
              </div>
            </div>
          </Panel>
          <Panel title="Service Record">
            <div className="space-y-2 text-[11px] font-mono">
              {[
                ["TASKS DONE", a.stats?.tasks_completed ?? 0, "text-ok"],
                ["TASKS FAILED", a.stats?.tasks_failed ?? 0, "text-bad"],
                ["TOKENS USED", `${((a.stats?.tokens_total ?? 0) / 1000).toFixed(1)}k`, "text-accent"],
                ["LAST ACTIVE", (a.stats?.last_task_at ?? a.last_heartbeat)?.slice(0, 16).replace("T", " ") || "—", "text-dim"],
                ["MODEL", a.model_name || "default", "text-dim"],
                ["TEMPERATURE", String(a.temperature ?? "—"), "text-dim"],
                ["MAX TOKENS", String(a.max_tokens ?? "—"), "text-dim"],
              ].map(([k, v, c]: any) => (
                <div key={k} className="flex justify-between gap-3">
                  <span className="text-faint">{k}</span>
                  <span className={c} style={{ maxWidth: "60%", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{v}</span>
                </div>
              ))}
            </div>
          </Panel>
          <Panel title="Direct Assignment">
            <Textarea value={assignText} onChange={e => setAssignText(e.target.value)} rows={4}
              placeholder="Give this unit a specific task…" />
            <Btn variant="solid" className="mt-2 w-full" onClick={assign} disabled={assignBusy || !assignText.trim()}>
              {assignBusy ? "Dispatching…" : "Assign Task"}
            </Btn>
            {assignedMission != null && (
              <div className="mt-2 text-[10px] font-mono text-ok">
                ✓ dispatched as mission #{assignedMission} — track it under OPERATIONS
              </div>
            )}
          </Panel>
        </div>
      </div>

      <Panel title={`Recent Operations — ${data.recent_tasks?.length ?? 0}`}>
        <div className="space-y-2">
          {(data.recent_tasks ?? []).length === 0 && (
            <EmptyState title="No prior operations" hint="Tasks assigned to this unit will appear here." />
          )}
          {data.recent_tasks.map((t: any) => (
            <div key={t.id} className="glass rounded-lg p-3.5">
              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-2 min-w-0">
                  <span className="font-mono text-[10px] text-faint">#{t.id}</span>
                  <span className="text-[12.5px] font-semibold text-ink truncate">{t.title}</span>
                </div>
                <Badge tone={missionTone(t.status)}>{t.status}</Badge>
              </div>
              <div className="text-[10px] font-mono text-faint mt-1">
                mission #{t.mission_id} · {fmtTime(t.created_at)}
                {t.tokens_used > 0 && ` · ${(t.tokens_used / 1000).toFixed(1)}k tok`}
              </div>
              {t.result && <div className="mt-2.5"><Markdown text={t.result} /></div>}
            </div>
          ))}
        </div>
      </Panel>
    </div>
  );
}
