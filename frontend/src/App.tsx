import { Component, Suspense, lazy, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { motion, AnimatePresence } from "framer-motion";
import Shell from "./components/Shell";
import type { View } from "./components/Shell";
import Command from "./pages/Command";
import { AgentsList, AgentProfile } from "./pages/Agents";
import { MissionsList, MissionDetail } from "./pages/Missions";
import Brain from "./pages/Brain";
import Feed from "./pages/Feed";
import Founder from "./pages/Founder";
import Settings from "./pages/Settings";
import Outputs from "./pages/Outputs";
import { Toaster, Spinner } from "./components/ui";
import { useOrg } from "./store";

// React Flow is the heaviest dependency — keep it out of the initial bundle.
const Network = lazy(() => import("./pages/Network"));

class ErrorBoundary extends Component<{ children: ReactNode }, { err: string | null }> {
  state = { err: null as string | null };
  static getDerivedStateFromError(e: unknown) {
    return { err: e instanceof Error ? e.message : String(e) };
  }
  render() {
    if (this.state.err) {
      return (
        <div className="h-full flex items-center justify-center text-[12px] text-bad p-8 text-center">
          <div>
            <div className="mb-2 font-mono">UI ERROR — the view crashed. Your data is safe; reload to continue.</div>
            <div className="text-faint text-[10px] font-mono break-all max-w-[560px]">{this.state.err}</div>
            <div className="flex items-center justify-center gap-2 mt-4">
              <button onClick={() => this.setState({ err: null })}
                className="btn btn-ghost">
                Try Again
              </button>
              <button onClick={() => location.reload()}
                className="btn btn-primary">
                Reload Application
              </button>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

function viewKey(v: View): string {
  switch (v.name) {
    case "agent": return `agent-${v.id}`;
    case "mission": return `mission-${v.id}`;
    default: return v.name;
  }
}

export default function App() {
  const refreshAgents = useOrg(s => s.refreshAgents);
  const refreshStatus = useOrg(s => s.refreshStatus);
  const refreshNotifications = useOrg(s => s.refreshNotifications);
  const initStream = useOrg(s => s.initStream);
  const [view, setView] = useState<View>({ name: "command" });

  useEffect(() => {
    refreshAgents(); refreshStatus(); refreshNotifications();
    initStream();
  }, []);

  const content = (() => {
    switch (view.name) {
      case "command": return <Command goMission={id => setView({ name: "mission", id })} goAgent={id => setView({ name: "agent", id })}
        goFeed={() => setView({ name: "feed" })} goMissions={() => setView({ name: "missions" })} />;
      case "network": return (
        <Suspense fallback={<div className="h-dvh flex items-center justify-center"><Spinner size={22} /></div>}>
          <Network goAgent={id => setView({ name: "agent", id })} />
        </Suspense>
      );
      case "agents": return <AgentsList goAgent={id => setView({ name: "agent", id })} />;
      case "agent": return <AgentProfile key={view.id} id={view.id} back={() => setView({ name: "agents" })} />;
      case "missions": return <MissionsList goMission={id => setView({ name: "mission", id })} />;
      case "mission": return <MissionDetail key={view.id} id={view.id} back={() => setView({ name: "missions" })} />;
      case "brain": return <Brain />;
      case "feed": return <Feed />;
      case "founder": return <Founder />;
      case "settings": return <Settings />;
      case "outputs": return <Outputs />;
    }
  })();

  // The boundary wraps each view (keyed by view) rather than the whole shell:
  // a crashing page can no longer take down navigation, and switching views
  // remounts it with a clean error state.
  return (
    <>
      <Shell view={view} setView={setView}>
        <AnimatePresence mode="wait" initial={false}>
          <motion.div key={viewKey(view)}
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }}
            className="min-h-full">
            <ErrorBoundary key={viewKey(view)}>{content}</ErrorBoundary>
          </motion.div>
        </AnimatePresence>
      </Shell>
      <Toaster />
    </>
  );
}
