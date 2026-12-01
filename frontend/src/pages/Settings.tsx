import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { Badge, Btn, Input, PageHeader, Panel, Skeleton, toast } from "../components/ui";

export default function Settings() {
  const [settings, setSettings] = useState<Record<string, string>>({});
  const [providers, setProviders] = useState<any>(null);
  const [integrations, setIntegrations] = useState<any[]>([]);
  const [diag, setDiag] = useState<any>(null);
  const [tools, setTools] = useState<any[]>([]);
  const [usage, setUsage] = useState<any>(null);
  const [usageError, setUsageError] = useState(false);
  const [saved, setSaved] = useState(false);
  const [backupMsg, setBackupMsg] = useState("");
  const [backups, setBackups] = useState<any[]>([]);
  const [restoring, setRestoring] = useState("");
  const [loaded, setLoaded] = useState(false);

  const load = () => {
    api.settings().then(r => setSettings(r.settings)).catch(() => {});
    api.providers().then(setProviders).catch(() => {});
    api.integrations().then(r => setIntegrations(r.integrations)).catch(() => {});
    api.diagnostics().then(setDiag).catch(() => {});
    api.tools().then(r => setTools(r.tools)).catch(() => {});
    api.systemUsage().then(u => { setUsage(u); setUsageError(false); })
      .catch(() => setUsageError(true));
    api.backups().then(r => setBackups(r.backups)).catch(() => {});
    setLoaded(true);
  };
  useEffect(load, []);

  async function save(patch: Record<string, string>) {
    const merged = { ...settings, ...patch };
    setSettings(merged);
    try {
      await api.putSettings(patch);
      setSaved(true); setTimeout(() => setSaved(false), 1500);
      toast("ok", "Settings saved");
    } catch (e: any) {
      setSettings(settings);
      toast("err", `Failed to save settings: ${e?.message ?? e}`);
    }
  }

  async function runBackup() {
    setBackupMsg("running…");
    try {
      const r = await api.backup();
      setBackupMsg(`backup written: ${r.backup} (${(r.bytes / 1024).toFixed(0)} KB)`);
      api.backups().then(x => setBackups(x.backups)).catch(() => {});
      toast("ok", `Backup written: ${r.backup}`);
    } catch (e: any) { setBackupMsg(`failed: ${e.message}`); toast("err", `Backup failed: ${e.message}`); }
  }

  async function runRestore(name: string) {
    const typed = prompt(
      `Restore database from "${name}"?\n\n` +
      `A pre-restore snapshot of the CURRENT database is taken automatically.\n` +
      `Type the backup filename to confirm:`);
    if (typed !== name) { setBackupMsg("restore cancelled"); return; }
    setRestoring(name); setBackupMsg("restoring…");
    try {
      const r = await api.restore(name, name);
      setBackupMsg(
        `restored ${r.restored_from} (pre-restore snapshot: ${r.pre_restore_backup})` +
        ` — integrity: ${r.integrity}. RESTART the backend to fully apply.`);
      api.backups().then(x => setBackups(x.backups)).catch(() => {});
      toast("ok", "Database restored — restart backend to fully apply");
    } catch (e: any) { setBackupMsg(`restore failed: ${e?.message ?? e}`); toast("err", `Restore failed: ${e?.message ?? e}`); }
    finally { setRestoring(""); }
  }

  const BOOL_KEYS = new Set(["briefing_enabled", "weekly_report_enabled", "agent_pause_all"]);
  const NUMERIC_KEYS: Record<string, [number, number]> = {
    briefing_hour: [0, 23], weekly_report_weekday: [0, 6], weekly_report_hour: [0, 23],
    quiet_hours_start: [0, 23], quiet_hours_end: [0, 23],
  };

  function saveField(key: string, raw: string) {
    if (BOOL_KEYS.has(key)) {
      if (raw === "true" || raw === "false") save({ [key]: raw });
      else { setSettings(s => ({ ...s, [key]: settings[key] ?? "" })); toast("err", `${key} must be true or false`); }
      return;
    }
    const range = NUMERIC_KEYS[key];
    if (range) {
      const n = parseInt(raw, 10);
      if (!Number.isFinite(n) || n < range[0] || n > range[1]) {
        setSettings(s => ({ ...s, [key]: settings[key] ?? "" }));
        toast("err", `${key} must be an integer ${range[0]}–${range[1]}`);
        return;
      }
      save({ [key]: String(n) });
      return;
    }
    save({ [key]: raw });
  }

  const editable = [
    ["briefing_enabled", "DAILY BRIEFING", "schedule the daily briefing"],
    ["briefing_hour", "BRIEFING HOUR", "0–23"],
    ["weekly_report_enabled", "WEEKLY REPORT", "schedule the weekly report"],
    ["weekly_report_weekday", "REPORT WEEKDAY", "0=Mon … 6=Sun"],
    ["weekly_report_hour", "REPORT HOUR", "0–23"],
    ["quiet_hours_start", "QUIET HOURS START", "0–23"],
    ["quiet_hours_end", "QUIET HOURS END", "0–23"],
    ["default_model", "DEFAULT MODEL", "e.g. qwen2.5:7b"],
    ["agent_pause_all", "PAUSE ALL AGENTS", "halt all agent execution"],
  ];

  return (
    <div className="p-6 max-w-[1160px] mx-auto space-y-5">
      <PageHeader title="System Config"
        sub="providers · integrations · diagnostics · parameters"
        right={saved ? <Badge tone="ok">SAVED</Badge> : null} />

      {!loaded ? (
        <Skeleton lines={8} className="h-72" />
      ) : (
        <>
          <Panel title="Model Providers">
            <div className="space-y-2">
              {(providers?.providers ?? []).map((p: any) => (
                <div key={p.name} className="glass rounded-lg p-3.5 flex items-center justify-between">
                  <div>
                    <div className="text-[13px] font-semibold text-ink">{p.name.toUpperCase()}</div>
                    <div className="text-[10px] font-mono text-faint">
                      {p.type === "local" ? "local inference · no cost" : "optional cloud · requires key in backend .env"}
                    </div>
                  </div>
                  <div className="flex items-center gap-3">
                    {p.models && p.models.length > 0 && (
                      <span className="text-[10px] font-mono text-dim">{p.models.length} models</span>
                    )}
                    <Badge tone={p.available ? "ok" : "dim"}>{p.available ? "AVAILABLE" : "UNAVAILABLE"}</Badge>
                  </div>
                </div>
              ))}
            </div>
            <p className="text-[10px] font-mono text-faint mt-3">
              API keys live only in backend .env — never exposed to this interface. No automatic paid fallback is configured.
            </p>
          </Panel>

          <Panel title="Integrations Registry">
            <div className="space-y-1.5">
              {integrations.map(i => (
                <div key={i.name} className="glass rounded-lg p-3 flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-[12.5px] font-semibold text-ink">{i.name}</span>
                      <Badge tone="dim">{i.kind}</Badge>
                      {i.required_key && <Badge tone="warn">needs {i.required_key}</Badge>}
                    </div>
                    <div className="text-[10px] font-mono text-faint mt-1">{i.detail}</div>
                  </div>
                  <Badge tone={i.available ? "ok" : i.configured ? "warn" : "dim"}>
                    {i.available ? "LIVE" : i.configured ? "CONFIGURED" : "OFF"}
                  </Badge>
                </div>
              ))}
              {integrations.length === 0 && <div className="text-[11px] font-mono text-faint py-2">loading…</div>}
            </div>
          </Panel>

          <Panel title="Tool Permissions">
            <div className="space-y-1 max-h-[280px] overflow-y-auto">
              {tools.map(t => (
                <div key={t.name} className="flex items-center gap-3 text-[10px] font-mono py-1.5 border-b border-edge/50">
                  <span className="w-36 text-accent truncate">{t.name}</span>
                  <Badge tone={t.risk === "read" ? "ok" : t.risk === "internal_write" ? "cyan" : "warn"}>{t.risk}</Badge>
                  {t.requires_mission && <Badge tone="dim">mission</Badge>}
                  <span className="text-faint truncate flex-1">{t.description}</span>
                  <span className="text-dim shrink-0 tabular">{t.agents?.length ?? 0} agents</span>
                </div>
              ))}
            </div>
          </Panel>

          <Panel title="System Diagnostics">
            {diag ? (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-5 text-[11px] font-mono">
                <div className="space-y-1.5">
                  <div className="text-faint mb-1.5 tracking-wider">DATABASE</div>
                  <div className="flex justify-between"><span className="text-dim">type</span><span>{diag.database.type}</span></div>
                  <div className="flex justify-between"><span className="text-dim">journal</span><span>{diag.database.wal ?? "—"}</span></div>
                  <div className="flex justify-between"><span className="text-dim">size</span><span className="tabular">{diag.database.size_bytes ? `${(diag.database.size_bytes / 1024).toFixed(0)} KB` : "—"}</span></div>
                  <div className="flex justify-between"><span className="text-dim">integrity</span><span className={diag.database.integrity === "ok" ? "text-ok" : "text-bad"}>{diag.database.integrity ?? "—"}</span></div>
                  <div className="flex justify-between"><span className="text-dim">uptime</span><span className="tabular">{Math.floor(diag.uptime_seconds / 60)}m</span></div>
                </div>
                <div className="space-y-1.5">
                  <div className="text-faint mb-1.5 tracking-wider">RECORDS</div>
                  {Object.entries(diag.table_counts ?? {}).map(([k, v]: any) => (
                    <div key={k} className="flex justify-between"><span className="text-dim">{k}</span><span className="tabular">{v}</span></div>
                  ))}
                  <div className="flex justify-between"><span className="text-dim">agents</span><span className="tabular">{diag.agents?.total} ({diag.agents?.custom} custom)</span></div>
                  <div className="flex justify-between"><span className="text-dim">python</span><span>{diag.python}</span></div>
                </div>
                <div className="md:col-span-2 space-y-1.5">
                  <div className="text-faint mb-1.5 tracking-wider">EXECUTION LIMITS (env config)</div>
                  {Object.entries(diag.config ?? {}).map(([k, v]: any) => (
                    <div key={k} className="flex justify-between"><span className="text-dim">{k}</span><span className="tabular">{String(v)}</span></div>
                  ))}
                </div>
              </div>
            ) : <Skeleton lines={5} />}
            <div className="mt-4 pt-3 border-t border-edge space-y-2.5">
              <div className="flex items-center gap-3 flex-wrap">
                <Btn variant="primary" onClick={runBackup}>Backup Database</Btn>
                <span className="text-[10px] font-mono text-faint">{backupMsg}</span>
              </div>
              {backups.length > 0 && (
                <div className="space-y-1 max-h-44 overflow-y-auto">
                  {backups.map(b => (
                    <div key={b.name} className="flex items-center gap-3 text-[10px] font-mono">
                      <span className="text-dim flex-1 truncate">{b.name}</span>
                      <span className="text-faint tabular">{(b.bytes / 1024).toFixed(0)} KB · {b.created_at?.slice(0, 16).replace("T", " ")}</span>
                      <Btn variant="ghost" className="!py-0.5 !px-2 !text-[9.5px]" onClick={() => runRestore(b.name)} disabled={restoring === b.name}>
                        {restoring === b.name ? "Restoring…" : "Restore"}
                      </Btn>
                    </div>
                  ))}
                </div>
              )}
              <p className="text-[10px] font-mono text-faint">
                Restore replaces the live database from a snapshot (DB only — output files are untouched).
                A pre-restore snapshot is always taken first. Restart the backend afterwards.
              </p>
            </div>
          </Panel>

          <Panel title="Usage & Cost Controls">
            {usage ? (
              <div className="space-y-3 text-[11px] font-mono">
                <div className="flex items-center gap-2 flex-wrap">
                  <Badge tone={usage.zero_budget_mode ? "ok" : "warn"}>
                    {usage.zero_budget_mode ? "ZERO-BUDGET MODE" : "COSTS POSSIBLE"}
                  </Badge>
                  <Badge tone="dim">env: {usage.app_env}</Badge>
                  <Badge tone={usage.auth_enabled ? "warn" : "dim"}>
                    auth {usage.auth_enabled ? "ON" : "off (local)"}
                  </Badge>
                  {usage.warnings?.map((w: string) => (
                    <Badge key={w} tone="warn">{w}</Badge>
                  ))}
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="space-y-1">
                    <div className="text-faint tracking-wider">AI REQUESTS — {usage.ai_requests}</div>
                    {(usage.by_provider_model ?? []).map((r: any, i: number) => (
                      <div key={i} className="flex justify-between gap-2">
                        <span className="text-dim truncate">{r.provider}/{r.model}</span>
                        <span className="text-faint tabular shrink-0">
                          {r.requests} req · {(r.prompt_tokens + r.completion_tokens).toLocaleString()} tok · {r.cost_estimate}
                        </span>
                      </div>
                    ))}
                    {(usage.by_provider_model ?? []).length === 0 && (
                      <div className="text-faint">no usage recorded yet</div>
                    )}
                  </div>
                  <div className="space-y-1">
                    <div className="text-faint tracking-wider">PROVIDERS</div>
                    {Object.entries(usage.providers ?? {}).map(([name, p]: any) => (
                      <div key={name} className="flex justify-between gap-2">
                        <span className="text-dim">{name}</span>
                        <span className={p.available ? "text-ok" : "text-faint"}>
                          {p.available ? "available" : "unavailable"}
                          {p.blocked_by_zero_budget ? " · blocked (zero-budget)" : ""}
                          {p.metered ? " · metered" : ""}
                        </span>
                      </div>
                    ))}
                    <div className="flex justify-between"><span className="text-dim">ollama</span>
                      <span className={usage.ollama_reachable ? "text-ok" : "text-bad"}>{usage.ollama_reachable ? "reachable" : "UNREACHABLE"}</span></div>
                    <div className="text-faint tracking-wider pt-1">JOBS</div>
                    {Object.entries(usage.jobs ?? {}).filter(([k]) => k !== "handlers").map(([k, v]) => (
                      <div key={k} className="flex justify-between"><span className="text-dim">{k}</span><span className="tabular">{String(v)}</span></div>
                    ))}
                  </div>
                </div>
                <p className="text-[10px] text-faint">
                  Costs show UNKNOWN unless provider pricing is configured — never estimated silently.
                  Set ZERO_BUDGET_MODE=true in backend .env to hard-block all metered providers.
                </p>
              </div>
            ) : usageError ? (
              <p className="text-[11px] font-mono text-bad">
                Failed to load usage data — backend unreachable or endpoint error.
                Retry by reloading this page.
              </p>
            ) : <Skeleton lines={4} />}
          </Panel>

          <Panel title="Operational Parameters">
            <div className="space-y-3">
              {editable.map(([key, label, hint]) => (
                <div key={key} className="flex items-center gap-4 flex-wrap">
                  <label htmlFor={`set-${key}`} className="w-56 text-[11px] font-mono text-dim">{label}</label>
                  {BOOL_KEYS.has(key) ? (
                    <select id={`set-${key}`}
                      value={settings[key] ?? "false"}
                      onChange={e => { setSettings(s => ({ ...s, [key]: e.target.value })); saveField(key, e.target.value); }}
                      className="select !w-auto !py-1.5 !text-[12px] !max-w-xs">
                      <option value="true">true</option>
                      <option value="false">false</option>
                    </select>
                  ) : (
                    <Input
                      id={`set-${key}`}
                      inputMode={NUMERIC_KEYS[key] ? "numeric" : undefined}
                      value={settings[key] ?? ""}
                      onChange={e => setSettings(s => ({ ...s, [key]: e.target.value }))}
                      onBlur={() => saveField(key, settings[key] ?? "")}
                      className="!flex-1 !max-w-xs"
                      placeholder={hint}
                    />
                  )}
                </div>
              ))}
            </div>
            <p className="text-[10px] font-mono text-faint mt-4">
              Quiet hours defer scheduled briefings/reports that would fire inside the window.
              Execution limits (steps, timeouts, budgets) are env-configured — see docs/SETUP.md.
            </p>
          </Panel>
        </>
      )}
    </div>
  );
}
