import { useEffect, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { prefetch, useDebounced, usePoll, type Row } from "../api";
import DataTable from "../components/DataTable";
import AiPanel from "../components/AiPanel";
import MessageList from "../components/MessageList";
import { Err, Loading, Panel } from "../components/ui";
import { AnimatedNumber, BarSpark, DotColumns, Gauge, RadialBars, Ring, TargetBar } from "../components/viz";
import { useDetail } from "../detail";
import { JOB_COLS, jobFormats } from "../details/Entities";
import { StatusChip } from "../format";
import { cpuOf, healthScore, num, useSummary } from "../summary";

const level = (pct: number, warn: number, bad: number) => (pct >= bad ? "bad" : pct >= warn ? "warn" : "ok");

const prefetchJob = (r: Row) => prefetch("/jobs/info", { job: String(r.job_name) }, 30000);

/** What each tab loads first. Hovering a tab, or idle time after start-up, warms these. */
export const TAB_PREFETCH: Record<string, () => void> = {
  jobs: () => prefetch("/dashboard/jobs", { sort: "cpu_time", limit: "1000" }),
  subsystems: () => prefetch("/dashboard/subsystems"),
  jobqueues: () => prefetch("/dashboard/job-queues"),
  outqueues: () => prefetch("/dashboard/output-queues"),
  schedule: () => prefetch("/schedule"),
  events: () => prefetch("/events", { hours: "1", min_severity: "0", limit: "500" }),
  system: () => { prefetch("/system/pools"); prefetch("/system/disks"); prefetch("/system/values"); },
};

/** Tabs live in the URL (`?tab=jobs`), so views can be linked and the back button works. */
function useTab() {
  const [params, setParams] = useSearchParams();
  const go = (tab: string, extra: Record<string, string> = {}) =>
    setParams(() => {
      const n = new URLSearchParams();
      n.set("tab", tab);
      Object.entries(extra).forEach(([k, v]) => v && n.set(k, v));
      return n;
    });
  return { tab: params.get("tab") ?? "overview", params, setParams, go };
}

function Delta({ series, unit = "" }: { series: number[]; unit?: string }) {
  if (series.length < 2) return <span className="delta flat">live</span>;
  const d = series[series.length - 1] - series[series.length - 2];
  if (Math.abs(d) < 0.05) return <span className="delta flat">steady</span>;
  return (
    <span className={`delta ${d > 0 ? "up" : "down"}`}>
      {d > 0 ? "+" : "−"} {Math.abs(d).toFixed(Math.abs(d) < 10 ? 1 : 0)}
      {unit}
    </span>
  );
}

function Metric({ label, unit, children, delta, delay, onClick }: { label: string; unit?: string; children: ReactNode; delta?: ReactNode; delay: number; onClick?: () => void }) {
  return (
    <div className={`metric ${onClick ? "pick" : ""}`} style={{ animationDelay: `${delay * 70}ms` }} onClick={onClick}>
      <div className="metric-top">
        <div className="metric-val">{children}</div>
        {delta}
      </div>
      <div className="metric-label">
        {label} {unit && <span>({unit})</span>}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ findings */

interface Finding { level: "critical" | "warning" | "info"; category: string; title: string; detail: string; target: { kind: string; args: string[] } | null }

function Findings() {
  const { data, error, loading } = usePoll<{ findings: Finding[]; counts: Record<string, number>; warnings: string[] }>("/findings", {}, 60000);
  const { open } = useDetail();
  const { go } = useTab();
  const [all, setAll] = useState(false);
  const [filter, setFilter] = useState<string | null>(null);

  const act = (f: Finding) => {
    const t = f.target;
    if (!t) return;
    if (t.kind === "events") go("events", { mid: t.args[0] });
    else if (t.kind === "system") go("system");
    else open(t.kind as never, ...t.args);
  };
  const list = (data?.findings ?? []).filter((f) => !filter || f.level === filter);
  const shown = all ? list : list.slice(0, 7);

  return (
    <Panel
      title="Needs attention"
      delay={0}
      hint="Found automatically: jobs waiting for a reply or a lock, long batch runs, held queues, severe messages in the recent history log. Click one to investigate."
      right={
        data && (
          <div className="chips">
            {(["critical", "warning", "info"] as const).map((l) => (
              <button key={l} className={`chip-btn ${l} ${filter === l ? "on" : ""}`} onClick={() => setFilter(filter === l ? null : l)}>
                {data.counts[l] ?? 0} {l}
              </button>
            ))}
          </div>
        )
      }
    >
      <Err msg={error} />
      {loading && <Loading text="Scanning the system" />}
      {data && list.length === 0 && <p className="muted empty">Nothing needs attention{filter ? ` at level ${filter}` : ""}.</p>}
      <div className="findings">
        {shown.map((f, i) => (
          <button key={i} className={`finding ${f.level}`} onClick={() => act(f)} style={{ animationDelay: `${i * 40}ms` }}>
            <i />
            <span className="cat">{f.category}</span>
            <span className="ft">
              <b>{f.title}</b>
              {f.detail && <small>{f.detail}</small>}
            </span>
            <em>›</em>
          </button>
        ))}
      </div>
      {list.length > 7 && <button className="ghost more" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${list.length}`}</button>}
    </Panel>
  );
}

/* ------------------------------------------------------------------ overview */

function Overview() {
  const { data, error, updated, hist } = useSummary();
  const subs = usePoll<{ rows: Row[] }>("/dashboard/subsystems", {}, 30000);
  const { open } = useDetail();
  const { go } = useTab();
  const s = data?.system;
  const cpu = cpuOf(s ?? null);
  const asp = num(s?.system_asp_used);
  const msgw = data?.msgw_jobs.length ?? 0;
  const score = healthScore(s ?? null, msgw);

  const subRows = (subs.data?.rows ?? []).filter((r) => r.status === "ACTIVE" || num(r.current_active_jobs) > 0);
  const radar = subRows.map((r) => ({ name: String(r.subsystem_description), value: num(r.current_active_jobs) })).sort((a, b) => b.value - a.value).slice(0, 40);
  const libOf = (name: string) => String(subRows.find((r) => r.subsystem_description === name)?.subsystem_description_library ?? "QSYS");

  return (
    <>
      <Err msg={error} />
      {data && Object.keys(data.errors).length > 0 && (
        <div className="error">Some sections are unavailable: {Object.entries(data.errors).map(([k, v]) => `${k} (${v})`).join("; ")}</div>
      )}
      {!data && !error && <Loading text="Reading system status" />}
      {s && (
        <div className="overview">
          <div className="col-left">
            <div className="metrics">
              <Metric label="CPU load" unit="%" delay={0} delta={<Delta series={hist.cpu} unit="%" />} onClick={() => go("jobs", { sort: "cpu_time" })}>
                <b><AnimatedNumber value={cpu} decimals={1} /></b><small>%</small>
                <BarSpark values={hist.cpu} max={100} />
              </Metric>
              <Metric label="ASP used" unit="%" delay={1} delta={<Delta series={hist.asp} unit="%" />} onClick={() => go("system")}>
                <b><AnimatedNumber value={asp} decimals={1} /></b><small>%</small>
                <TargetBar pct={asp} target={num(data?.asp[0]?.storage_threshold_percentage ?? 90)} level={level(asp, 80, 90)} />
              </Metric>
              <Metric label="Active jobs" delay={2} delta={<Delta series={hist.active} />} onClick={() => go("jobs")}>
                <b><AnimatedNumber value={num(s.active_jobs_in_system)} /></b>
                <BarSpark values={hist.active} />
              </Metric>
              <Metric label="Jobs in MSGW" unit="waiting" delay={3} delta={<Delta series={hist.msgw} />} onClick={() => go("jobs", { status: "MSGW" })}>
                <b className={msgw ? "bad-text" : ""}><AnimatedNumber value={msgw} /></b>
                <BarSpark values={hist.msgw} max={Math.max(5, ...hist.msgw)} />
              </Metric>
              <Metric label="Main storage" unit="GB" delay={4} onClick={() => go("system")}>
                <b><AnimatedNumber value={num(s.main_storage_size) / 1048576} /></b><small>GB</small>
                <TargetBar pct={100} />
              </Metric>
              <Metric label="Temp storage" unit="MB" delay={5} onClick={() => go("jobs", { sort: "temporary_storage" })}>
                <b><AnimatedNumber value={num(s.current_temporary_storage)} /></b><small>MB</small>
                <TargetBar pct={num(s.maximum_temporary_storage_used) ? (num(s.current_temporary_storage) / num(s.maximum_temporary_storage_used)) * 100 : 0} />
              </Metric>
            </div>

            <Panel title="Subsystem radar" delay={3} hint="Each bar is a subsystem and its length is the active job count. Click a bar to dive in.">
              {subs.loading ? <Loading text="Mapping subsystems" /> : <RadialBars items={radar} centerLabel="active jobs in subsystems" onPick={(n) => open("sbs", n, libOf(n))} />}
            </Panel>
          </div>

          <div className="col-right">
            <Findings />
            <AiPanel scope={{ type: "system" }} title="AI briefing" hint="Gemini reads the findings, job states, queues and schedule above and writes a ranked operations briefing." askLabel="Ask about the system, for example: why are batch jobs slow?" />

            <Panel title="System snapshot" delay={1} right={<span className="muted small">{updated ? `updated ${updated.toLocaleTimeString()}` : ""}</span>}>
              <div className="snap">
                <div><Ring pct={cpu} /><b><AnimatedNumber value={cpu} decimals={1} />%</b><span>CPU</span></div>
                <div><Ring pct={asp} /><b><AnimatedNumber value={asp} decimals={1} />%</b><span>ASP</span></div>
                <div className="pick" onClick={() => go("jobs")}><b className="big"><AnimatedNumber value={num(s.total_jobs_in_system)} /></b><span>Jobs in system</span></div>
                <div className="pick" onClick={() => go("jobs", { type: "INT" })}><b className="big"><AnimatedNumber value={num(s.jobs_signed_on)} /></b><span>Signed on</span></div>
                <div className="pick" onClick={() => go("jobs", { type: "BCH", status: "RUN" })}><b className="big"><AnimatedNumber value={num(s.batch_running)} /></b><span>Batch running</span></div>
                <div className="pick" onClick={() => go("jobqueues")}><b className="big"><AnimatedNumber value={num(s.batch_held_on_jobq)} /></b><span>Held on queue</span></div>
              </div>
            </Panel>

            <div className="two">
              <Panel title="System health" delay={2} hint="Score from CPU load, storage use and jobs waiting on a message.">
                <Gauge value={score} caption="Health score" />
                <div className="mini-stats">
                  <div><span>CPU</span><b>{cpu.toFixed(1)}%</b></div>
                  <div><span>ASP</span><b>{asp.toFixed(1)}%</b></div>
                  <div><span>MSGW</span><b>{msgw}</b></div>
                </div>
              </Panel>
              <Panel title="Jobs by status" delay={3} hint="Click a column to list those jobs.">
                <DotColumns
                  items={data!.job_status_counts.slice(0, 9).map((r) => ({ label: String(r.job_status), value: num(r.job_count), bad: r.job_status === "MSGW" }))}
                  onPick={(st) => go("jobs", { status: st })}
                />
              </Panel>
            </div>

            <Panel title="Jobs waiting on a message (MSGW)" delay={4}>
              <DataTable rows={data!.msgw_jobs} filterable={false} empty="No jobs are waiting on a message" accent="job_name" formats={jobFormats} onRowClick={(r) => open("job", String(r.job_name))} onRowHover={prefetchJob} />
            </Panel>
            <Panel title="Top CPU jobs" delay={5}>
              <DataTable rows={data!.top_cpu_jobs} filterable={false} accent="job_name" formats={jobFormats} onRowClick={(r) => open("job", String(r.job_name))} onRowHover={prefetchJob} />
            </Panel>
          </div>
        </div>
      )}
    </>
  );
}

/* ------------------------------------------------------------------ jobs */

const STATUSES = ["RUN", "MSGW", "LCKW", "DEQW", "TIMW", "DLYW", "EVTW", "SELW", "SIGW", "PSRW", "DSPW", "HLD", "DSC"];

function Jobs() {
  const { params, setParams } = useTab();
  const init = {
    status: params.get("status") ?? "", subsystem: params.get("subsystem") ?? "", user: params.get("user") ?? "",
    name: params.get("name") ?? "", type: params.get("type") ?? "", sort: params.get("sort") ?? "cpu_time",
  };
  const [f, setF] = useState(init);
  const applied = useDebounced(f, 350); // filters apply as you type
  const [auto, setAuto] = useState(false);
  const { open } = useDetail();
  const { data, error, loading, refreshing, reload } = usePoll<{ rows: Row[] }>(
    "/dashboard/jobs", { status: applied.status, subsystem: applied.subsystem, user: applied.user, name: applied.name, job_type: applied.type, sort: applied.sort, limit: "1000" }, auto ? 15000 : 0);

  useEffect(() => {
    // keep the URL in step so the view can be shared
    setParams((p) => {
      const n = new URLSearchParams();
      n.set("tab", "jobs");
      if (p.get("d")) n.set("d", p.get("d")!);
      Object.entries(applied).forEach(([k, v]) => v && n.set(k, v));
      return n;
    }, { replace: true });
  }, [applied]); // eslint-disable-line react-hooks/exhaustive-deps

  const quick = (patch: Partial<typeof f>) => setF({ ...f, ...patch });

  return (
    <Panel title="Active jobs" hint="WRKACTJOB with everything. Filters apply as you type. Click any job for its attributes, job log, locks, open files and call stack." right={refreshing && data ? <span className="syncing">updating</span> : undefined}>
      <form className="row tight" onSubmit={(e) => e.preventDefault()}>
        <input placeholder="job name contains" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        <input placeholder="status" list="statuses" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value.toUpperCase() })} />
        <datalist id="statuses">{STATUSES.map((s) => <option key={s} value={s} />)}</datalist>
        <input placeholder="subsystem" value={f.subsystem} onChange={(e) => setF({ ...f, subsystem: e.target.value.toUpperCase() })} />
        <input placeholder="user" value={f.user} onChange={(e) => setF({ ...f, user: e.target.value.toUpperCase() })} />
        <select value={f.type} onChange={(e) => setF({ ...f, type: e.target.value })}>
          <option value="">Any type</option>
          {["BCH", "INT", "ASJ", "PJ", "SBS", "SYS", "WTR", "BCI"].map((t) => <option key={t}>{t}</option>)}
        </select>
        <select value={f.sort} onChange={(e) => setF({ ...f, sort: e.target.value })}>
          <option value="cpu_time">Sort: CPU time</option>
          <option value="temporary_storage">Sort: temp storage</option>
          <option value="disk_io">Sort: disk I/O</option>
          <option value="threads">Sort: threads</option>
          <option value="name">Sort: name</option>
        </select>
        <label className="check"><input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} /> refresh (15 s)</label>
      </form>
      <div className="quick">
        <button className="ghost" onClick={() => quick({ status: "MSGW" })}>MSGW</button>
        <button className="ghost" onClick={() => quick({ status: "LCKW" })}>LCKW</button>
        <button className="ghost" onClick={() => quick({ type: "BCH", status: "RUN" })}>Batch running</button>
        <button className="ghost" onClick={() => quick({ sort: "temporary_storage" })}>Most temp storage</button>
        <button className="ghost" onClick={() => setF({ status: "", subsystem: "", user: "", name: "", type: "", sort: "cpu_time" })}>Clear</button>
        <button className="ghost" onClick={reload}>Reload</button>
      </div>
      <Err msg={error} />
      {loading ? <Loading text="Listing jobs" rows={8} /> : data && (
        <div className={refreshing ? "dim-refresh" : ""}>
          <DataTable rows={data.rows} columns={JOB_COLS} accent="job_name" formats={jobFormats} exportName="active-jobs"
            facets={["job_status", "job_type", "subsystem", "authorization_name"]}
            onRowClick={(r) => open("job", String(r.job_name))} onRowHover={prefetchJob} />
        </div>
      )}
    </Panel>
  );
}

/* ------------------------------------------------------------------ simple list tabs */

function ListTab({ path, title, hint, columns, accent, pick, exportName }: { path: string; title: string; hint?: string; columns?: string[]; accent?: string; pick: (r: Row) => void; exportName: string }) {
  const { data, error, loading } = usePoll<{ rows: Row[] }>(path, {}, 30000);
  return (
    <Panel title={title} hint={hint}>
      <Err msg={error} />
      {loading ? <Loading /> : <DataTable rows={data?.rows} columns={columns} accent={accent} onRowClick={pick} exportName={exportName} />}
    </Panel>
  );
}

function Schedule() {
  const { data, error, loading } = usePoll<{ rows: Row[] }>("/schedule", {}, 60000);
  const { open } = useDetail();
  const rows = data?.rows ?? [];
  const byStatus = rows.reduce<Record<string, number>>((m, r) => ((m[String(r.status)] = (m[String(r.status)] ?? 0) + 1), m), {});
  return (
    <Panel title="Job schedule entries (WRKJOBSCDE)" hint="Every entry with its next run and the outcome of the last submission. Click one for the command and the job queue.">
      <Err msg={error} />
      {loading ? <Loading /> : (
        <>
          <div className="chips">{Object.entries(byStatus).map(([s, n]) => <span key={s} className="chip"><StatusChip value={s} /> {n}</span>)}</div>
          <DataTable
            rows={rows}
            columns={["scheduled_job_entry_number", "scheduled_job_name", "status", "frequency", "scheduled_days", "scheduled_time", "next_submission_date", "last_successful_submission_timestamp", "last_attempted_submission_status", "job_queue_name", "user_profile_for_submitted_job", "command_string"]}
            accent="scheduled_job_name"
            exportName="job-schedule"
            onRowClick={(r) => open("sched", String(r.scheduled_job_entry_number))}
          />
        </>
      )}
    </Panel>
  );
}

function Events() {
  const { params } = useTab();
  const { open } = useDetail();
  const [mode, setMode] = useState<"history" | "operator">("history");
  const init = { hours: params.get("hours") ?? "1", sev: params.get("sev") ?? "0", mid: params.get("mid") ?? "", q: params.get("q") ?? "", job: params.get("job") ?? "" };
  const [f, setF] = useState(init);
  const applied = useDebounced(f, 600); // the history log is slow to read, so wait for a pause in typing
  const hist = usePoll<{ rows: Row[] }>(mode === "history" ? "/events" : "/events/operator", mode === "history" ? { hours: applied.hours, min_severity: applied.sev, message_id: applied.mid, q: applied.q, job: applied.job, limit: "500" } : {}, 0);
  const rows = hist.data?.rows ?? [];
  const sevCount = (min: number) => rows.filter((r) => num(r.severity) >= min).length;

  return (
    <Panel title="Events" hint="The system history log (DSPLOG): job starts and ends, abnormal ends, security and hardware messages. Click an entry for the second-level text and the job that sent it.">
      <div className="seg">
        <button className={mode === "history" ? "active" : ""} onClick={() => setMode("history")}>History log</button>
        <button className={mode === "operator" ? "active" : ""} onClick={() => setMode("operator")}>System operator (QSYSOPR)</button>
      </div>
      {mode === "history" && (
        <form className="row tight" onSubmit={(e) => e.preventDefault()}>
          <select value={f.hours} onChange={(e) => setF({ ...f, hours: e.target.value })}>
            {["1", "4", "12", "24", "72"].map((h) => <option key={h} value={h}>Last {h} h</option>)}
          </select>
          <select value={f.sev} onChange={(e) => setF({ ...f, sev: e.target.value })}>
            <option value="0">All severities</option><option value="30">30+ errors</option><option value="40">40+ severe</option><option value="60">60+</option>
          </select>
          <input placeholder="message id (CPF*)" value={f.mid} onChange={(e) => setF({ ...f, mid: e.target.value })} />
          <input placeholder="text contains" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} />
          <input placeholder="job" value={f.job} onChange={(e) => setF({ ...f, job: e.target.value })} />
        </form>
      )}
      <Err msg={hist.error} />
      {hist.loading ? <Loading text="Reading the history log (can take 10 to 30 s on a busy system)" rows={8} /> : (
        <div className={hist.refreshing ? "dim-refresh" : ""}>
          <div className="chips">
            <span className="chip">{rows.length} entries</span>
            <span className="chip"><i className="sevdot bad" /> {sevCount(60)} at 60+</span>
            <span className="chip"><i className="sevdot warn" /> {sevCount(30)} at 30+</span>
          </div>
          <MessageList rows={rows} onJob={(j) => open("job", j)} empty={mode === "operator" ? "No messages in QSYSOPR, or your profile cannot read it" : "No log entries match"} />
        </div>
      )}
    </Panel>
  );
}

function System() {
  const pools = usePoll<{ rows: Row[] }>("/system/pools", {}, 30000);
  const disks = usePoll<{ rows: Row[] }>("/system/disks", {}, 60000);
  const [q, setQ] = useState("");
  const [applied, setApplied] = useState("");
  const vals = usePoll<{ rows: Row[] }>("/system/values", { q: applied }, 0);
  return (
    <>
      <Panel title="Memory pools" hint="Faults and ineligible threads show a pool that is too small. Click a row for every column.">
        <Err msg={pools.error} />
        {pools.loading ? <Loading /> : <DataTable rows={pools.data?.rows} expandable accent="pool_name" exportName="memory-pools" />}
      </Panel>
      <Panel title="Disk units" hint="Percent used, busy time and SSD wear. Click a row for every column.">
        <Err msg={disks.error} />
        {disks.loading ? <Loading /> : <DataTable rows={disks.data?.rows} expandable accent="unit_number" exportName="disk-units" maxHeight={380} />}
      </Panel>
      <Panel title="System values" hint="WRKSYSVAL. Search by name or description, and click a row for the shipped default.">
        <form className="row tight" onSubmit={(e) => { e.preventDefault(); setApplied(q); }}>
          <input placeholder="QCCSID, security, date…" value={q} onChange={(e) => setQ(e.target.value)} />
          <button>Search</button>
        </form>
        <Err msg={vals.error} />
        {vals.loading ? <Loading /> : <DataTable rows={vals.data?.rows} columns={["system_value_name", "system_value", "category", "text_description"]} expandable accent="system_value_name" exportName="system-values" maxHeight={420} />}
      </Panel>
    </>
  );
}

/* ------------------------------------------------------------------ shell */

const TABS: [string, string][] = [
  ["overview", "Overview"], ["jobs", "Jobs"], ["subsystems", "Subsystems"], ["jobqueues", "Job queues"],
  ["outqueues", "Output queues"], ["schedule", "Schedule"], ["events", "Events"], ["system", "System"],
];

export default function Dashboard() {
  const { tab, go } = useTab();
  const { open } = useDetail();
  return (
    <>
      <div className="tabs">
        {TABS.map(([k, name]) => (
          <button key={k} className={k === tab ? "active" : ""} onClick={() => go(k)} onMouseEnter={() => TAB_PREFETCH[k]?.()}>{name}</button>
        ))}
      </div>
      <div key={tab} className="fade-in">
        {tab === "overview" && <Overview />}
        {tab === "jobs" && <Jobs />}
        {tab === "subsystems" && (
          <ListTab path="/dashboard/subsystems" title="Subsystems" hint="Click a subsystem to see its jobs, storage pools and description."
            columns={["subsystem_description", "subsystem_description_library", "status", "current_active_jobs", "maximum_active_jobs", "subsystem_monitor_job", "text_description"]}
            accent="subsystem_description" exportName="subsystems" pick={(r) => open("sbs", String(r.subsystem_description), String(r.subsystem_description_library))} />
        )}
        {tab === "jobqueues" && (
          <ListTab path="/dashboard/job-queues" title="Job queues" hint="Click a queue to see the jobs waiting on it."
            columns={["job_queue_name", "job_queue_library", "job_queue_status", "number_of_jobs", "held_jobs", "released_jobs", "scheduled_jobs", "subsystem_name", "maximum_active_jobs", "active_jobs", "text_description"]}
            accent="job_queue_name" exportName="job-queues" pick={(r) => open("jobq", String(r.job_queue_name), String(r.job_queue_library))} />
        )}
        {tab === "outqueues" && (
          <ListTab path="/dashboard/output-queues" title="Output queues" hint="Spooled output waiting to print. Click a queue to list its spooled files."
            accent="output_queue_name" exportName="output-queues" pick={(r) => open("outq", String(r.output_queue_name), String(r.output_queue_library_name))} />
        )}
        {tab === "schedule" && <Schedule />}
        {tab === "events" && <Events />}
        {tab === "system" && <System />}
      </div>
    </>
  );
}
