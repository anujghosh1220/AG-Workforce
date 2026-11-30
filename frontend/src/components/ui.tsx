import type { ReactNode } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { create } from "zustand";

/* ================= Design-system primitives ================= */

export function Panel({ title, right, children, className = "", pad = true }: {
  title?: string; right?: ReactNode; children: ReactNode; className?: string; pad?: boolean;
}) {
  return (
    <section className={`panel ${className}`}>
      {title && (
        <header className="flex items-center justify-between gap-3 px-4 py-3 border-b hairline">
          <h3 className="text-[10.5px] font-mono uppercase tracking-[0.2em] text-dim">{title}</h3>
          {right}
        </header>
      )}
      <div className={pad ? "p-4" : ""}>{children}</div>
    </section>
  );
}

export function PageHeader({ title, sub, right, children }: {
  title: string; sub?: string; right?: ReactNode; children?: ReactNode;
}) {
  return (
    <div className="flex items-end justify-between gap-4 flex-wrap">
      <div>
        <h1 className="text-xl font-semibold text-ink tracking-tight">{title}</h1>
        {sub && <p className="text-[11px] font-mono text-dim mt-1">{sub}</p>}
        {children}
      </div>
      {right}
    </div>
  );
}

/* ---------- Status ---------- */

export const STATUS_META: Record<string, { color: string; label: string; active: boolean }> = {
  IDLE:        { color: "#7d8aa3", label: "IDLE",      active: false },
  PAUSED:      { color: "#7d8aa3", label: "PAUSED",    active: false },
  QUEUED:      { color: "#fbbf24", label: "QUEUED",    active: true  },
  THINKING:    { color: "#22d3ee", label: "THINKING",  active: true  },
  RESEARCHING: { color: "#22d3ee", label: "RESEARCHING", active: true },
  EXECUTING:   { color: "#60a5fa", label: "WORKING",    active: true  },
  WAITING:     { color: "#a78bfa", label: "WAITING",    active: true  },
  BLOCKED:     { color: "#fbbf24", label: "BLOCKED",    active: true  },
  PLANNING:    { color: "#22d3ee", label: "PLANNING",   active: true  },
  RUNNING:     { color: "#60a5fa", label: "RUNNING",    active: true  },
  COMPLETED:   { color: "#34d399", label: "DONE",       active: false },
  FAILED:      { color: "#fb7185", label: "FAILED",     active: false },
  ERROR:       { color: "#fb7185", label: "ERROR",      active: false },
  CANCELLED:   { color: "#7d8aa3", label: "CANCELLED",  active: false },
};

export function statusMeta(s: string) { return STATUS_META[s] ?? STATUS_META.IDLE; }

/** Single source of truth for "is this unit actively working right now". */
export function isAgentActive(a: { status?: string; enabled?: boolean }): boolean {
  return !!a.enabled && statusMeta(a.status ?? "IDLE").active;
}

export function StatusDot({ status, size = 8, className = "" }: { status: string; size?: number; className?: string }) {
  const m = statusMeta(status);
  return (
    <span className={`relative inline-flex shrink-0 ${className}`} style={{ width: size, height: size }}
      title={m.label} role="img" aria-label={`status ${m.label}`}>
      {m.active && <span className="absolute inline-flex h-full w-full rounded-full bg-current opacity-40 node-active" style={{ color: m.color }} />}
      <span className="relative inline-flex rounded-full" style={{ width: size, height: size, background: m.color, opacity: 0.95 }} />
    </span>
  );
}

export function Badge({ children, tone = "dim" }: { children: ReactNode; tone?: "dim" | "cyan" | "violet" | "ok" | "warn" | "bad" | "info" }) {
  const tones: Record<string, string> = {
    dim: "text-faint border-edge2", cyan: "text-accent border-accent/30",
    violet: "text-violet border-violet/30", ok: "text-ok border-ok/30",
    warn: "text-warn border-warn/30", bad: "text-bad border-bad/30",
    info: "text-info border-info/30",
  };
  return <span className={`badge ${tones[tone]}`}>{children}</span>;
}

/* ---------- Agent identity ---------- */

// Deterministic identity hue from agent id — stable across sessions.
const AVATAR_HUES: [number, number][] = [[200, 215], [265, 280], [160, 175], [30, 45], [185, 200]];
export function agentHue(id: string): number {
  let h = 0;
  for (const c of id) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  const [a, b] = AVATAR_HUES[h % AVATAR_HUES.length];
  return a + (h % (b - a));
}

export function AgentAvatar({ id, name, size = 36, ring = false }: {
  id: string; name?: string; size?: number; ring?: boolean;
}) {
  const hue = agentHue(id);
  const initials = (name ?? id).split(/[\s_]+/).map(w => w[0]).slice(0, 2).join("").toUpperCase();
  return (
    <span
      className="relative inline-flex items-center justify-center rounded-md font-mono font-bold shrink-0 select-none"
      style={{
        width: size, height: size, fontSize: Math.max(9, size * 0.34),
        background: `linear-gradient(140deg, hsl(${hue} 60% 22%), hsl(${hue + 30} 55% 12%))`,
        border: `1px solid hsl(${hue} 70% 45% / ${ring ? 0.65 : 0.3})`,
        color: `hsl(${hue} 80% 78%)`,
        boxShadow: ring ? `0 0 14px hsl(${hue} 80% 50% / 0.25)` : "none",
      }}
      aria-hidden="true"
    >
      {initials}
    </span>
  );
}

/* ---------- Controls ---------- */

export function Btn({ variant = "ghost", className = "", children, ...rest }: {
  variant?: "primary" | "solid" | "ghost" | "danger" | "ok";
  className?: string; children: ReactNode;
} & React.ButtonHTMLAttributes<HTMLButtonElement>) {
  const v = { primary: "btn-primary", solid: "btn-solid", ghost: "btn-ghost", danger: "btn-danger", ok: "btn-ok" }[variant];
  return <button className={`btn ${v} ${className}`} {...rest}>{children}</button>;
}

export function Input(props: React.InputHTMLAttributes<HTMLInputElement>) {
  return <input className={`input ${props.className ?? ""}`} {...props} />;
}
export function Select(props: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return <select className={`select ${props.className ?? ""}`} {...props} />;
}
export function Textarea(props: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea className={`textarea ${props.className ?? ""}`} {...props} />;
}

export function Chip({ active, onClick, children }: {
  active?: boolean; onClick?: () => void; children: ReactNode;
}) {
  return <button type="button" onClick={onClick} aria-pressed={!!active} className={`chip ${active ? "chip-on" : ""}`}>{children}</button>;
}

/* ---------- Feedback states ---------- */

export function Skeleton({ className = "", lines = 3 }: { className?: string; lines?: number }) {
  return (
    <div className={`space-y-2 ${className}`} aria-hidden="true">
      {Array.from({ length: lines }).map((_, i) => (
        <div key={i} className="skeleton h-3" style={{ width: `${88 - i * 14}%` }} />
      ))}
    </div>
  );
}

export function EmptyState({ icon, title, hint, action }: {
  icon?: ReactNode; title: string; hint?: string; action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center py-10 px-4 text-center">
      {icon && <div className="text-faint mb-3 opacity-70">{icon}</div>}
      <div className="text-[13px] font-medium text-inkdim">{title}</div>
      {hint && <div className="text-[11px] font-mono text-faint mt-1.5 max-w-sm">{hint}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="flex flex-col items-center justify-center py-10 px-4 text-center">
      <div className="text-[13px] font-medium text-bad">{message}</div>
      {onRetry && <Btn variant="primary" className="mt-4" onClick={onRetry}>Retry</Btn>}
    </div>
  );
}

export function Spinner({ size = 14 }: { size?: number }) {
  return (
    <span className="inline-block rounded-full border-2 border-edge2 border-t-accent animate-spin"
      style={{ width: size, height: size }} aria-label="loading" />
  );
}

export function Progress({ value, max = 100, tone = "accent", className = "", label }: {
  value: number; max?: number; tone?: "accent" | "ok" | "warn" | "bad" | "violet";
  className?: string; label?: string;
}) {
  const pct = Math.max(0, Math.min(100, (value / max) * 100));
  const colors = { accent: "#38bdf8", ok: "#34d399", warn: "#fbbf24", bad: "#fb7185", violet: "#a78bfa" };
  return (
    <div className={`h-1 rounded-full bg-white/[0.05] overflow-hidden ${className}`} role="progressbar"
      aria-label={label} aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}>
      <motion.div
        initial={{ width: 0 }} animate={{ width: `${pct}%` }}
        transition={{ duration: 0.6, ease: [0.16, 1, 0.3, 1] }}
        className="h-full rounded-full"
        style={{ background: colors[tone], boxShadow: `0 0 8px ${colors[tone]}66` }}
      />
    </div>
  );
}

/* ---------- Toasts ---------- */

interface Toast { id: number; kind: "ok" | "err" | "info"; text: string }
let toastId = 0;
export const useToasts = create<{ toasts: Toast[]; push: (kind: Toast["kind"], text: string) => void; dismiss: (id: number) => void }>(set => ({
  toasts: [],
  push: (kind, text) => {
    const id = ++toastId;
    set(s => ({ toasts: [...s.toasts.slice(-4), { id, kind, text }] }));
    setTimeout(() => set(s => ({ toasts: s.toasts.filter(t => t.id !== id) })), 4200);
  },
  dismiss: id => set(s => ({ toasts: s.toasts.filter(t => t.id !== id) })),
}));

export function toast(kind: Toast["kind"], text: string) { useToasts.getState().push(kind, text); }

export function Toaster() {
  const toasts = useToasts(s => s.toasts);
  const dismiss = useToasts(s => s.dismiss);
  return (
    <div className="fixed bottom-5 right-5 z-[100] flex flex-col gap-2 items-end pointer-events-none" role="status" aria-live="polite">
      <AnimatePresence>
        {toasts.map(t => (
          <motion.button
            key={t.id}
            layout initial={{ opacity: 0, y: 12, scale: 0.97 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, scale: 0.96 }}
            transition={{ duration: 0.22, ease: [0.16, 1, 0.3, 1] }}
            onClick={() => dismiss(t.id)}
            className={`pointer-events-auto glass rounded-lg px-4 py-2.5 text-left max-w-sm toast-in border-l-2 ${
              t.kind === "ok" ? "border-l-ok" : t.kind === "err" ? "border-l-bad" : "border-l-accent"
            }`}
          >
            <div className={`text-[11px] font-mono ${t.kind === "ok" ? "text-ok" : t.kind === "err" ? "text-bad" : "text-accent"}`}>
              {t.kind === "ok" ? "✓" : t.kind === "err" ? "✕" : "ℹ"}
            </div>
            <div className="text-[12px] text-inkdim mt-0.5">{t.text}</div>
          </motion.button>
        ))}
      </AnimatePresence>
    </div>
  );
}

/* ---------- Markdown ---------- */

export function Markdown({ text }: { text: string }) {
  const lines = text.split("\n");
  return (
    <div className="text-[13px] leading-relaxed text-inkdim space-y-1">
      {lines.map((line, i) => {
        if (/^#{1,4}\s/.test(line)) {
          const level = line.match(/^#+/)![0].length;
          const cls = level <= 2 ? "text-[15px] font-semibold text-ink" : "text-[13px] font-semibold text-ink";
          return <div key={i} className={cls}>{renderInline(line.replace(/^#+\s*/, ""))}</div>;
        }
        if (/^\s*[-*]\s/.test(line)) {
          return <div key={i} className="flex gap-2 pl-2"><span className="text-accent">▸</span><span>{renderInline(line.replace(/^\s*[-*]\s*/, ""))}</span></div>;
        }
        if (/^\s*\d+\.\s/.test(line)) {
          return <div key={i} className="flex gap-2 pl-2"><span className="text-faint font-mono">{line.match(/\d+/)![0]}.</span><span>{renderInline(line.replace(/^\s*\d+\.\s*/, ""))}</span></div>;
        }
        if (!line.trim()) return <div key={i} className="h-1" />;
        return <div key={i}>{renderInline(line)}</div>;
      })}
    </div>
  );
}

function renderInline(s: string) {
  const parts: ReactNode[] = [];
  const regex = /(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))/g;
  let last = 0, m: RegExpExecArray | null, k = 0;
  while ((m = regex.exec(s))) {
    if (m.index > last) parts.push(s.slice(last, m.index));
    const tok = m[0];
    if (tok.startsWith("**")) parts.push(<strong key={k++} className="text-ink font-semibold">{tok.slice(2, -2)}</strong>);
    else if (tok.startsWith("`")) parts.push(<code key={k++} className="font-mono text-[12px] bg-white/5 px-1 rounded text-accent">{tok.slice(1, -1)}</code>);
    else {
      const lm = tok.match(/\[([^\]]+)\]\(([^)]+)\)/);
      if (lm) {
        const href = lm[2];
        const safe = /^(https?:\/\/|\/|#|\.)/i.test(href) && !href.startsWith("//")
          && !/^\s*javascript:/i.test(href);
        parts.push(safe
          ? <a key={k++} href={href} target="_blank" rel="noreferrer" className="text-accent hover:underline">{lm[1]}</a>
          : <span key={k++} className="text-accent">{lm[1]}</span>);
      }
    }
    last = m.index + tok.length;
  }
  if (last < s.length) parts.push(s.slice(last));
  return parts;
}

/* ---------- Derived helpers ---------- */

export function fmtTime(ts?: string | null) {
  if (!ts) return "—";
  try { return new Date(ts).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }); }
  catch { return ts.slice(0, 16).replace("T", " "); }
}

export function fmtClock(ts?: string | null) {
  if (!ts) return "";
  try { return new Date(ts).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }); }
  catch { return ts.slice(11, 19); }
}

export function missionTone(status: string): "ok" | "bad" | "cyan" | "warn" | "dim" {
  if (status === "COMPLETED") return "ok";
  if (status === "FAILED") return "bad";
  if (["RUNNING", "PLANNING", "QUEUED"].includes(status)) return "cyan";
  if (status === "CANCELLED") return "dim";
  return "warn";
}

export function taskTone(status: string): "ok" | "bad" | "cyan" | "warn" | "dim" {
  if (status === "COMPLETED") return "ok";
  if (status === "FAILED") return "bad";
  if (status === "RUNNING") return "cyan";
  if (["CANCELLED"].includes(status)) return "dim";
  return "warn";
}
