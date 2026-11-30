import { create } from "zustand";
import { api, IS_CLOUD_DEMO } from "./lib/api";

// Absolute API base for SSE; empty = same-origin. Never localhost in public builds.
const API_BASE: string = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/+$/, "");

export type AgentStatus =
  | "IDLE" | "QUEUED" | "THINKING" | "RESEARCHING" | "EXECUTING"
  | "WAITING" | "BLOCKED" | "COMPLETED" | "ERROR" | "PAUSED";

interface OrgState {
  username: string;
  agents: any[];
  status: any;
  missions: any[];
  notifications: any[];
  unread: number;
  liveEvents: { ts: number; event: string; data: any }[];
  paused: boolean;

  refreshAgents: () => Promise<void>;
  refreshStatus: () => Promise<void>;
  refreshMissions: () => Promise<void>;
  refreshNotifications: () => Promise<void>;
  pushEvent: (event: string, data: any) => void;
  initStream: () => void;
}

export const useOrg = create<OrgState>((set, get) => ({
  username: "founder",
  agents: [],
  status: null,
  missions: [],
  notifications: [],
  unread: 0,
  liveEvents: [],
  paused: false,

  async refreshAgents() {
    try {
      const r = await api.agents();
      set({ agents: r.agents });
    } catch { /* backend unreachable — keep last known state */ }
  },
  async refreshStatus() {
    try {
      const r = await api.status();
      set({ status: r });
    } catch { /* ignore */ }
  },
  async refreshMissions() {
    try {
      const r = await api.missions();
      set({ missions: r.missions });
    } catch { /* ignore */ }
  },
  async refreshNotifications() {
    try {
      const r = await api.notifications();
      set({
        notifications: r.notifications,
        unread: r.notifications.filter((n: any) => !n.read).length,
      });
    } catch { /* ignore */ }
  },
  pushEvent(event, data) {
    set((s) => ({
      liveEvents: [...s.liveEvents.slice(-199), { ts: Date.now(), event, data }],
    }));
    // Coalesce bursts: agent/task/mission events arrive in waves during a
    // mission — refresh at most once per 800ms instead of 3 GETs per event.
    if (event === "agent_status" || event === "task_update" ||
        event === "mission_update" || event === "collaboration.message.created" ||
        event.startsWith("collaboration.")) {
      scheduleRefresh(get);
    }
    if (event === "notification") get().refreshNotifications();
  },
  initStream() {
    if ((window as any).__agw_stream) return;
    if (IS_CLOUD_DEMO && !API_BASE) return; // no backend in hosted demo mode
    (window as any).__agw_stream = true;
    const es = new EventSource(`${API_BASE}/api/stream`);
    es.onmessage = (e) => {
      try {
        const msg = JSON.parse(e.data);
        // Backend sends {"event": ..., "data": {...}}; data may already be an
        // object — only parse when it is a string.
        const inner = typeof msg.data === "string"
          ? JSON.parse(msg.data)
          : (msg.data ?? {});
        get().pushEvent(msg.event ?? "message", inner);
      } catch { /* ignore malformed */ }
    };
    es.onerror = () => { /* EventSource auto-reconnects */ };
  },
}));

let _refreshTimer: ReturnType<typeof setTimeout> | null = null;
function scheduleRefresh(get: () => OrgState) {
  if (_refreshTimer) return;
  _refreshTimer = setTimeout(() => {
    _refreshTimer = null;
    const s = get();
    s.refreshAgents();
    s.refreshStatus();
    s.refreshMissions();
  }, 800);
}
