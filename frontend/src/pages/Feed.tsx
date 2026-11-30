import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { useOrg } from "../store";
import { Badge, Btn, EmptyState, Input, PageHeader, Panel, Select, Skeleton, toast } from "../components/ui";

const PRI_TONE: Record<string, "bad" | "warn" | "cyan" | "dim"> = {
  critical: "bad", high: "warn", normal: "cyan", low: "dim",
};

const TYPE_TONE: Record<string, "violet" | "cyan" | "dim" | "warn" | "ok"> = {
  mission: "violet", brain: "cyan", notification: "warn", output: "ok",
};

const TYPE_ICON: Record<string, string> = {
  mission: "◈", brain: "◉", notification: "◔", output: "▤", task: "▸", agent: "◍",
};

export default function Feed() {
  const refreshNotifications = useOrg(s => s.refreshNotifications);
  const [items, setItems] = useState<any[]>([]);
  const [cats, setCats] = useState<string[]>([]);
  const [agent, setAgent] = useState("");
  const [category, setCategory] = useState("");
  const [priority, setPriority] = useState("");
  const [loading, setLoading] = useState(true);

  const [agentInput, setAgentInput] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setAgent(agentInput.trim()), 400);
    return () => clearTimeout(t);
  }, [agentInput]);
  const load = () => {
    const p = new URLSearchParams();
    if (agent) p.set("agent", agent);
    if (category) p.set("category", category);
    if (priority) p.set("priority", priority);
    api.feed(p.toString()).then(r => {
      setItems(r.items);
      setCats(c => [...new Set([...c, ...r.items.map(i => i.category).filter(Boolean)])]);
    }).catch(() => {})
      .finally(() => setLoading(false));
  };
  useEffect(() => { load(); }, [agent, category, priority]);
  useEffect(() => {
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, [agent, category, priority]);

  const unreadCount = items.filter(i => i.type === "notification" && !i.read).length;

  async function markRead(it: any) {
    const nid = parseInt(String(it.id).replace(/^n/, ""), 10);
    if (!nid) return;
    try {
      await api.markRead(nid);
      setItems(prev => prev.map(x => x.id === it.id ? { ...x, read: true } : x));
      refreshNotifications();
    } catch { toast("err", "mark read failed"); }
  }

  async function markAll() {
    try {
      await api.markAllRead();
      setItems(prev => prev.map(x => ({ ...x, read: true })));
      refreshNotifications();
      toast("ok", "All notifications marked read");
    } catch { toast("err", "mark all read failed"); }
  }

  return (
    <div className="p-6 max-w-[960px] mx-auto space-y-5">
      <PageHeader title="Signals — Intelligence Feed"
        sub="chronological stream of organisational events"
        right={unreadCount > 0 && (
          <Btn variant="primary" onClick={markAll}>Mark all read ({unreadCount})</Btn>
        )} />

      <div className="flex gap-2 flex-wrap items-center">
        <Select value={priority} onChange={e => setPriority(e.target.value)} className="!w-auto !py-1.5 !text-[11px]">
          <option value="">ALL PRIORITIES</option>
          <option value="critical">CRITICAL</option><option value="high">HIGH</option>
          <option value="normal">NORMAL</option><option value="low">LOW</option>
        </Select>
        <Select value={category} onChange={e => setCategory(e.target.value)} className="!w-auto !py-1.5 !text-[11px]">
          <option value="">ALL CATEGORIES</option>
          {cats.map(c => <option key={c} value={c}>{c.toUpperCase()}</option>)}
        </Select>
        <Input value={agentInput} onChange={e => setAgentInput(e.target.value)} placeholder="filter by agent id…" className="!w-52 !py-1.5 !text-[11px]" />
      </div>

      <Panel pad={false}>
        <div className="p-3 space-y-2">
          {loading ? (
            <Skeleton lines={6} />
          ) : items.length === 0 ? (
            <EmptyState title="Feed is quiet" hint="Organisational events — missions, Brain writes, notifications — will appear here as they happen." />
          ) : items.map(it => (
            <div key={it.id} className={`glass rounded-lg p-3.5 transition-colors ${it.type === "notification" && !it.read ? "border-l-2 border-l-accent" : ""}`}>
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-[13px] text-faint w-4 text-center">{TYPE_ICON[it.type] ?? "·"}</span>
                <Badge tone={PRI_TONE[it.priority] ?? "dim"}>{it.priority}</Badge>
                <Badge tone={TYPE_TONE[it.type] ?? "dim"}>{it.type}</Badge>
                {it.agent && <span className="text-[10px] font-mono text-accent">{it.agent}</span>}
                {it.category && <span className="text-[10px] font-mono text-faint">{it.category}</span>}
                {it.type === "notification" && !it.read && (
                  <button onClick={() => markRead(it)} title="mark this notification as read"
                    className="text-[9px] font-bold font-mono text-faint hover:text-accent border border-edge rounded px-1.5 py-0.5 transition-colors">
                    MARK READ
                  </button>
                )}
                <span className="text-[10px] font-mono text-faint ml-auto tabular">{it.ts?.slice(0, 19).replace("T", " ")}</span>
              </div>
              <div className="text-[12.5px] font-semibold text-ink mt-1.5">{it.title}</div>
              {it.body && <div className="text-[11px] text-dim mt-1 line-clamp-3 whitespace-pre-wrap">{it.body}</div>}
            </div>
          ))}
        </div>
      </Panel>
    </div>
  );
}
