import { memo, useMemo, useState } from "react";
import type { Node, Edge, NodeProps } from "@xyflow/react";
import { ReactFlow, Background, BezierEdge, Controls, Handle, MiniMap, Position } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useOrg } from "../store";
import Comms from "../components/Comms";
import { AgentAvatar, Chip, Input, STATUS_META, statusMeta } from "../components/ui";

const DIVISIONS = [
  { name: "EXECUTIVE",      x: 40,  y: 20 },
  { name: "MARKETING",      x: 40,  y: 300 },
  { name: "RESEARCH & INTEL", x: 620, y: 20 },
  { name: "COMMS & SALES",  x: 620, y: 300 },
  { name: "BUSINESS & OPS", x: 1150, y: 160 },
  { name: "TECHNICAL",      x: 880,  y: 480 },
  { name: "CUSTOM",         x: 400,  y: 560 },
];

function clusterOf(div: string): string {
  const d = (div ?? "").toLowerCase();
  if (d.includes("executive")) return "EXECUTIVE";
  if (d.includes("marketing")) return "MARKETING";
  if (d.includes("research") || d.includes("intel")) return "RESEARCH & INTEL";
  if (d.includes("communication") || d.includes("sales")) return "COMMS & SALES";
  if (d.includes("business") || d.includes("operation")) return "BUSINESS & OPS";
  if (d.includes("technical") || d.includes("develop")) return "TECHNICAL";
  // Unknown/custom divisions land in CUSTOM — never mislabel them EXECUTIVE.
  return "CUSTOM";
}

const AgentNode = memo(({ data, selected }: NodeProps) => {
  const a: any = (data as any).agent;
  const enabled = a.enabled;
  const m = statusMeta(enabled ? a.status : "PAUSED");
  const active = enabled && m.active;
  return (
    <div
      className="transition-all duration-200"
      style={{
        width: 190,
        background: "linear-gradient(165deg, rgba(20,27,43,0.95), rgba(10,14,22,0.95))",
        border: `1px solid ${selected ? m.color : m.color + "55"}`,
        borderRadius: 10,
        padding: "11px 13px",
        boxShadow: active ? `0 0 22px ${m.color}30, inset 0 0 0 1px ${m.color}15` : selected ? `0 0 0 1px ${m.color}60` : "0 4px 16px rgba(0,0,0,0.35)",
        opacity: enabled ? 1 : 0.55,
        cursor: "pointer",
      }}
    >
      {/* Invisible handles give edges real anchor points — without them
          React Flow cannot compute edge geometry and renders nothing. */}
      <Handle type="target" position={Position.Left} isConnectable={false} style={{ opacity: 0, width: 1, height: 1 }} />
      <Handle type="source" position={Position.Right} isConnectable={false} style={{ opacity: 0, width: 1, height: 1 }} />
      <div className="flex items-center gap-2.5">
        <AgentAvatar id={a.id} name={a.name} size={30} ring={active} />
        <div className="min-w-0 flex-1">
          <div className="text-[12px] font-semibold text-ink leading-tight truncate">{a.name}</div>
          <div className="text-[8.5px] font-mono uppercase tracking-[0.14em] text-faint truncate">{a.division || "unit"}</div>
        </div>
        <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ background: m.color, boxShadow: active ? `0 0 6px ${m.color}` : "none" }} />
      </div>
      <div className="flex items-center justify-between mt-2">
        <span className="text-[9px] font-mono tracking-[0.1em]" style={{ color: m.color }}>{m.label}</span>
        {a.current_task_id ? (
          <span className="text-[9px] font-mono text-accent/80">task #{a.current_task_id}</span>
        ) : null}
      </div>
    </div>
  );
});
AgentNode.displayName = "AgentNode";

const nodeTypes = { agent: AgentNode };
// RF v11 replaces (not merges) built-in edge types when edgeTypes is passed —
// register the default bezier explicitly or every edge silently fails to render.
const edgeTypes = { default: BezierEdge };

export default function Network({ goAgent }: { goAgent: (id: string) => void }) {
  const agents = useOrg(s => s.agents);
  const [tab, setTab] = useState<"topology" | "comms">("topology");
  const [query, setQuery] = useState("");
  const [busyOnly, setBusyOnly] = useState(false);

  const { nodes, edges, matchCount } = useMemo(() => {
    const q = query.trim().toLowerCase();
    const filtered = agents.filter(a => {
      if (busyOnly && !(a.enabled && statusMeta(a.status).active)) return false;
      if (q && !((a.name ?? "").toLowerCase().includes(q) || a.id.includes(q) || (a.division ?? "").toLowerCase().includes(q))) return false;
      return true;
    });
    const byDiv = new Map<string, any[]>();
    filtered.forEach(a => {
      const key = clusterOf(a.division);
      const list = byDiv.get(key) ?? [];
      list.push(a); byDiv.set(key, list);
    });
    const nodes: Node[] = [];
    const edges: Edge[] = [];
    // Cluster labels as non-interactive background nodes.
    const usedDivs = new Set<string>();
    DIVISIONS.forEach(d => {
      const all = byDiv.get(d.name) ?? [];
      if (!all.length) return;
      usedDivs.add(d.name);
      all.forEach((a, i) => {
        nodes.push({
          id: a.id, type: "agent", draggable: true,
          position: { x: d.x + (i % 3) * 215, y: d.y + Math.floor(i / 3) * 108 },
          data: { agent: a },
        });
      });
    });
    filtered.forEach(a => {
      (a.can_delegate_to ?? []).forEach((t: string) => {
        if (!agents.some(x => x.id === t)) return;
        // Only draw an edge if both endpoints are currently visible.
        if (!filtered.some(x => x.id === t)) return;
        const busy = [a, agents.find(x => x.id === t)].some(x => x && statusMeta(x.status).active && x.enabled);
        edges.push({
          id: `${a.id}-${t}`, source: a.id, target: t, type: "default",
          animated: busy,
          style: { stroke: busy ? "rgba(56,189,248,0.45)" : "rgba(120,160,255,0.14)", strokeWidth: busy ? 1.4 : 1 },
        });
      });
    });
    return { nodes, edges, matchCount: filtered.length };
  }, [agents, query, busyOnly]);

  const busyCount = agents.filter(a => a.enabled && statusMeta(a.status).active).length;

  return (
    <div className="h-dvh flex flex-col">
      <div className="px-6 pt-5 pb-3 flex items-center justify-between gap-4 flex-wrap shrink-0">
        <div>
          <h1 className="text-xl font-semibold text-ink tracking-tight">Agent Mesh</h1>
          <p className="text-[11px] font-mono text-dim mt-0.5">
            {tab === "topology"
              ? `${matchCount}/${agents.length} units · ${busyCount} active · edges = delegation authority`
              : "agent-to-agent collaboration · discussions · evidence challenges"}
          </p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          {tab === "topology" && (
            <>
              <Input value={query} onChange={e => setQuery(e.target.value)}
                placeholder="filter units…" className="!w-44 !py-1.5 !text-[11px]" />
              <Chip active={busyOnly} onClick={() => setBusyOnly(!busyOnly)}>busy only</Chip>
            </>
          )}
          <div className="flex rounded-md border border-edge overflow-hidden">
            {(["topology", "comms"] as const).map(t => (
              <button key={t} onClick={() => setTab(t)}
                className={`px-3 py-1.5 text-[10px] font-mono tracking-wider transition-colors ${tab === t ? "bg-accent/15 text-accent" : "text-dim hover:text-inkdim"}`}>
                {t === "topology" ? "TOPOLOGY" : "COLLABORATION"}
              </button>
            ))}
          </div>
        </div>
      </div>

      {tab === "comms" ? (
        <div className="flex-1 min-h-0"><Comms /></div>
      ) : (
        <div className="flex-1 min-h-0 relative">
          {/* Legend generated from the canonical status map — cannot drift. */}
          <div className="absolute bottom-4 left-4 z-10 glass rounded-lg px-3 py-2 flex flex-wrap gap-x-3 gap-y-1 max-w-[360px]">
            {(["IDLE", "QUEUED", "THINKING", "EXECUTING", "WAITING", "RUNNING", "COMPLETED", "FAILED"] as const).map(s => (
              <span key={s} className="flex items-center gap-1.5 text-[9px] font-mono text-dim" title={s}>
                <span className="w-1.5 h-1.5 rounded-full" style={{ background: STATUS_META[s].color }} />{STATUS_META[s].label}
              </span>
            ))}
          </div>
          {nodes.length === 0 ? (
            <div className="h-full flex items-center justify-center text-[12px] font-mono text-faint">
              {agents.length === 0 ? "loading mesh…" : "no units match the current filter"}
            </div>
          ) : (
            <ReactFlow
              nodes={nodes}
              edges={edges}
              nodeTypes={nodeTypes}
              edgeTypes={edgeTypes}
              fitView
              fitViewOptions={{ padding: 0.15 }}
              minZoom={0.25}
              maxZoom={1.6}
              onNodeClick={(_, n) => goAgent(n.id)}
              nodesDraggable
              nodesConnectable={false}
            >
              <Background color="rgba(120,160,255,0.05)" gap={36} size={1} />
              <Controls showInteractive={false} className="!bg-panel !border-edge [&>button]:!bg-panel2 [&>button]:!border-edge [&>button]:!text-dim [&>button:hover]:!text-ink" />
              <MiniMap
                pannable zoomable
                nodeColor={(n) => {
                  const a = (n.data as any)?.agent;
                  if (!a) return "transparent";
                  return statusMeta(a.enabled ? a.status : "PAUSED").color;
                }}
                maskColor="rgba(5,7,11,0.75)"
                style={{ background: "rgba(8,11,18,0.85)", border: "1px solid rgba(148,178,255,0.1)", borderRadius: 8 }}
              />
            </ReactFlow>
          )}
        </div>
      )}
    </div>
  );
}
