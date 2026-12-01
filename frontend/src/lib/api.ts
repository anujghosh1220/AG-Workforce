// Deployment mode. "local" (default): same-origin /api via the FastAPI
// backend or the Vite dev proxy. "cloud-demo": static hosting (e.g.
// Cloudflare Pages) with NO live backend — the app renders the demo
// experience and never attempts localhost/private-network requests.
export const APP_MODE: string = import.meta.env.VITE_APP_MODE ?? "local";
export const IS_CLOUD_DEMO = APP_MODE === "cloud-demo";

// Optional absolute API base for a future hosted backend. Empty = same-origin.
// Never point this at localhost/127.0.0.1 in a public deployment.
const API_BASE: string = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/+$/, "");

function url(path: string): string {
  return `${API_BASE}${path}`;
}

async function req<T>(path: string, opts: RequestInit = {}): Promise<T> {
  if (IS_CLOUD_DEMO && !API_BASE) {
    throw new Error("cloud-demo mode: no backend configured (set VITE_API_BASE_URL to enable)");
  }
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(opts.headers as Record<string, string>),
  };
  const r = await fetch(url(path), { ...opts, headers });
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json() as Promise<T>;
}

export const api = {
  command: (instruction: string) =>
    req<{ mission: { id: number } }>("/api/command", {
      method: "POST", body: JSON.stringify({ instruction }),
    }),
  missions: () => req<{ missions: any[] }>("/api/missions"),
  mission: (id: number) => req<any>(`/api/missions/${id}`),
  cancelMission: (id: number) =>
    req(`/api/missions/${id}/cancel`, { method: "POST" }),
  retryMission: (id: number) =>
    req<{ retried: number }>(`/api/missions/${id}/retry`, { method: "POST" }),
  agents: () => req<{ agents: any[] }>("/api/agents"),
  agent: (id: string) => req<any>(`/api/agents/${id}`),
  assignAgent: (id: string, instruction: string) =>
    req<{ mission_id: number }>(`/api/agents/${id}/assign`, {
      method: "POST", body: JSON.stringify({ instruction }),
    }),
  enableAgent: (id: string) => req(`/api/agents/${id}/enable`, { method: "POST" }),
  disableAgent: (id: string) => req(`/api/agents/${id}/disable`, { method: "POST" }),
  createAgent: (body: any) => req("/api/agents", { method: "POST", body: JSON.stringify(body) }),
  updateAgent: (id: string, body: any) =>
    req(`/api/agents/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteAgent: (id: string) => req(`/api/agents/${id}`, { method: "DELETE" }),
  outputs: () => req<any>("/api/outputs"),
  outputFile: async (name: string) => {
    if (IS_CLOUD_DEMO && !API_BASE) {
      throw new Error("cloud-demo mode: no backend configured (set VITE_API_BASE_URL to enable)");
    }
    const r = await fetch(url(`/api/outputs/file/${encodeURIComponent(name)}`));
    if (!r.ok) throw new Error(`${r.status}`);
    return r.text();
  },
  integrations: () => req<any>("/api/integrations"),
  diagnostics: () => req<any>("/api/system/diagnostics"),
  tools: () => req<any>("/api/tools"),
  backup: () => req<any>("/api/system/backup", { method: "POST" }),
  backups: () => req<{ backups: any[]; live_db: string }>("/api/system/backups"),
  restore: (backup: string, confirm: string) =>
    req<any>("/api/system/restore", { method: "POST", body: JSON.stringify({ backup, confirm }) }),
  brainRecords: (q = "", kind = "", mode = "hybrid", includeArchived = false) =>
    req<{ records: any[] }>(`/api/brain/records?q=${encodeURIComponent(q)}&kind=${kind}&mode=${mode}&include_archived=${includeArchived}&limit=100`),
  brainRecord: (id: number) => req<any>(`/api/brain/records/${id}`),
  brainSearch: (q: string, mode = "hybrid", kind = "") =>
    req<{ records: any[] }>(`/api/brain/search?q=${encodeURIComponent(q)}&mode=${mode}&kind=${kind}`),
  brainCreate: (body: any) => req("/api/brain/records", { method: "POST", body: JSON.stringify(body) }),
  brainUpdate: (id: number, body: any) =>
    req(`/api/brain/records/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  brainDelete: (id: number) => req(`/api/brain/records/${id}`, { method: "DELETE" }),
  brainArchive: (id: number, archived = true) =>
    req(`/api/brain/records/${id}/archive?archived=${archived}`, { method: "POST" }),
  brainVerify: (id: number) => req(`/api/brain/records/${id}/verify`, { method: "POST" }),
  brainRelated: (id: number) => req<{ related: any[] }>(`/api/brain/records/${id}/related`),
  brainGraph: () => req<any>("/api/brain/graph?limit=300"),
  brainRecalls: () => req<{ recalls: any[] }>("/api/brain/recalls?limit=100"),
  brainStats: () => req<any>("/api/brain/stats"),
  brainRebuildEmbeddings: () => req("/api/brain/embeddings/rebuild", { method: "POST" }),
  brainPending: () => req<{ records: any[] }>("/api/brain/pending"),
  brainConfirm: (id: number) => req(`/api/brain/records/${id}/confirm`, { method: "POST" }),
  commsMessages: (missionId: number, threadId?: number) =>
    req<{ messages: any[] }>(`/api/comms/missions/${missionId}/messages${threadId ? `?thread_id=${threadId}` : ""}`),
  commsThreads: (missionId: number) =>
    req<{ threads: any[] }>(`/api/comms/missions/${missionId}/threads`),
  commsActivity: (missionId: number) =>
    req<any>(`/api/comms/missions/${missionId}/activity`),
  commsResolveThread: (threadId: number) =>
    req(`/api/comms/threads/${threadId}/resolve`, { method: "POST", body: JSON.stringify({ resolved_by: "founder" }) }),
  feed: (params = "") => req<{ items: any[] }>(`/api/feed?${params}`),
  notifications: () => req<{ notifications: any[] }>("/api/notifications"),
  markRead: (id: number) => req(`/api/notifications/${id}/read`, { method: "POST" }),
  markAllRead: () => req("/api/notifications/read-all", { method: "POST" }),
  approvals: () => req<{ approvals: any[] }>("/api/approvals"),
  resolveApproval: (id: number, approve: boolean) =>
    req(`/api/approvals/${id}/resolve`, { method: "POST", body: JSON.stringify({ approve }) }),
  settings: () => req<{ settings: Record<string, string> }>("/api/settings"),
  putSettings: (values: Record<string, string>) =>
    req("/api/settings", { method: "PUT", body: JSON.stringify({ values }) }),
  providers: () => req<any>("/api/providers"),
  systemUsage: () => req<any>("/api/system/usage"),
  systemJobs: (status = "") => req<any>(`/api/system/jobs${status ? `?status=${status}` : ""}`),
  status: () => req<any>("/api/status"),
  founderContext: () => req<any>("/api/founder/context"),
  addFounderNote: (body: any) => req("/api/founder/context", { method: "POST", body: JSON.stringify(body) }),
  deleteFounderNote: (id: number) => req(`/api/founder/context/${id}`, { method: "DELETE" }),
};
