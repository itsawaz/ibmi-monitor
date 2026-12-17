import { useState } from "react";
import { usePoll, type Row } from "../api";
import AiPanel from "../components/AiPanel";
import DataTable from "../components/DataTable";
import MessageList from "../components/MessageList";
import RecordView, { type FieldGroup } from "../components/RecordView";
import { Err, Loading } from "../components/ui";
import { AnimatedNumber } from "../components/viz";
import { useDetail } from "../detail";
import { fmtDuration, StatusChip } from "../format";

const GROUPS: FieldGroup[] = [
  { title: "Identity", keys: ["job_name", "job_user", "job_number", "job_name_short", "authorization_name", "job_type", "job_type_enhanced", "function_type", "function", "job_status", "server_type", "client_ip_address", "job_user_identity*"] },
  { title: "Where it runs", keys: ["subsystem", "subsystem_library_name", "memory_pool", "pool_name", "system_pool_id", "run_priority", "time_slice", "workload_group", "maximum_active_threads"] },
  { title: "Time", keys: ["job_entered_system_time", "job_active_time", "elapsed_time", "default_wait", "job_end_reason", "end_status", "maximum_processing_time_allowed"] },
  { title: "Resources", keys: ["cpu_time", "elapsed_cpu*", "temporary_storage", "peak_temporary_storage", "maximum_temporary_storage_allowed", "qtemp_size", "total_disk_io_count", "elapsed_*disk*", "thread_count", "page_faults", "elapsed_page_fault_count"] },
  { title: "Waits and locks", keys: ["database_lock_wait*", "non_database_lock_wait*", "internal_machine_lock_wait*", "total_response_time", "elapsed_total_response_time", "interactive_transactions", "elapsed_interaction_count"] },
  { title: "Queues and descriptions", keys: ["job_description*", "job_queue*", "output_queue*"] },
  { title: "SQL", keys: ["sql_*"] },
  { title: "Locale", keys: ["ccsid", "default_ccsid", "language_id", "date_format", "date_separator", "time_separator", "decimal_format", "sort_sequence*", "timezone*"] },
];

const TABS = ["Overview", "AI analysis", "Job log", "History log", "Locks", "Open files", "Call stack"];

function Stat({ label, value, children }: { label: string; value?: number; children?: React.ReactNode }) {
  return (
    <div className="stat">
      <b>{children ?? (value !== undefined ? <AnimatedNumber value={value} /> : "-")}</b>
      <span>{label}</span>
    </div>
  );
}

function LogTab({ job }: { job: string }) {
  const [minSev, setMinSev] = useState("0");
  const [q, setQ] = useState("");
  const [applied, setApplied] = useState("");
  const [newest, setNewest] = useState(true);
  const [auto, setAuto] = useState(false);
  const { data, error, loading, reload } = usePoll<{ rows: Row[] }>(
    "/jobs/log", { job, min_severity: minSev, q: applied, newest_first: newest, limit: "400" }, auto ? 8000 : 0);
  const { open } = useDetail();
  return (
    <>
      <form className="row tight" onSubmit={(e) => { e.preventDefault(); setApplied(q); }}>
        <select value={minSev} onChange={(e) => setMinSev(e.target.value)}>
          <option value="0">All messages</option>
          <option value="10">Severity 10+ (warnings)</option>
          <option value="30">Severity 30+ (errors)</option>
          <option value="40">Severity 40+ (severe)</option>
          <option value="60">Severity 60+</option>
        </select>
        <input placeholder="Search text, message id or program" value={q} onChange={(e) => setQ(e.target.value)} />
        <button>Search</button>
        <label className="check"><input type="checkbox" checked={newest} onChange={(e) => setNewest(e.target.checked)} /> newest first</label>
        <label className="check"><input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} /> follow (8 s)</label>
        <button type="button" className="ghost" onClick={reload}>Reload</button>
      </form>
      <Err msg={error} />
      {loading ? <Loading text="Reading job log" /> : data && <MessageList rows={data.rows} onJob={(j) => open("job", j)} empty="The job log has no messages that match" />}
    </>
  );
}

function HistoryTab({ job }: { job: string }) {
  const [hours, setHours] = useState("4");
  const { data, error, loading } = usePoll<{ rows: Row[] }>("/events", { job, hours, limit: "300" }, 0);
  const { open } = useDetail();
  return (
    <>
      <div className="row tight">
        <select value={hours} onChange={(e) => setHours(e.target.value)}>
          {["1", "4", "12", "24", "72"].map((h) => <option key={h} value={h}>Last {h} h</option>)}
        </select>
        <span className="muted small">System history log (DSPLOG) entries sent by this job. Longer ranges are slower on a busy system.</span>
      </div>
      <Err msg={error} />
      {loading ? <Loading text="Reading the history log" /> : data && <MessageList rows={data.rows} onJob={(j) => open("job", j)} empty={`No history log entries for this job in the last ${hours} h`} />}
    </>
  );
}

function TableTab({ path, job, onRow, expandable, empty }: { path: string; job: string; onRow?: (r: Row) => void; expandable?: boolean; empty: string }) {
  const { data, error, loading } = usePoll<{ rows: Row[] }>(path, { job }, 0);
  return (
    <>
      <Err msg={error} />
      {loading ? <Loading /> : data && <DataTable rows={data.rows} empty={empty} onRowClick={onRow} expandable={expandable} exportName={path.replace("/jobs/", "job-")} />}
    </>
  );
}

function WaitingWhy({ job }: { job: string }) {
  const { data, error } = usePoll<{ rows: Row[] }>("/jobs/log", { job, limit: "5" }, 0);
  return (
    <div className="callout">
      <h4>Why is it waiting? Latest job log messages</h4>
      {error ? <p className="muted small">{error}</p> : data && <MessageList rows={data.rows} empty="No messages" />}
    </div>
  );
}

export default function JobDetail({ job }: { job: string }) {
  const { data, error, loading } = usePoll<{ source: string; job: Row | null; notes: string[] }>("/jobs/info", { job }, 10000);
  const [tab, setTab] = useState("Overview");
  const { open } = useDetail();
  const j = data?.job;
  const tabs = j?.sql_statement_text ? [...TABS, "SQL"] : TABS;

  if (loading) return <Loading text="Loading job" />;
  if (error) return <Err msg={error} />;

  const status = String(j?.job_status ?? "");
  return (
    <>
      <div className="d-head">
        <div>
          <h2>{job}</h2>
          <div className="d-sub">
            {j && <StatusChip value={status} />}
            {j && <span>{String(j.subsystem ?? "")}</span>}
            {j && <span>{String(j.job_type ?? "")}</span>}
            {j?.function && <span>{String(j.function)}</span>}
            {data?.source === "job_info" && <span className="note">not active</span>}
          </div>
        </div>
      </div>

      {!j && (
        <div className="callout">
          <h4>Job not found</h4>
          <p className="muted small">It may have ended, or your profile cannot see it. You can still look at what it wrote to the history log.</p>
        </div>
      )}

      {j && (
        <div className="stats">
          <Stat label="CPU time">{fmtDuration(Number(j.cpu_time ?? 0))}</Stat>
          <Stat label="Temp storage (MB)" value={Number(j.temporary_storage ?? 0)} />
          <Stat label="Peak temp (MB)" value={Number(j.peak_temporary_storage ?? 0)} />
          <Stat label="Disk I/O" value={Number(j.total_disk_io_count ?? 0)} />
          <Stat label="Threads" value={Number(j.thread_count ?? 0)} />
          <Stat label="Priority" value={Number(j.run_priority ?? 0)} />
          <Stat label="Lock waits" value={Number(j.database_lock_waits ?? 0) + Number(j.non_database_lock_waits ?? 0)} />
          <Stat label="Active since">{String(j.job_active_time ?? j.job_entered_system_time ?? "-").slice(5, 16)}</Stat>
        </div>
      )}

      <div className="tabs inner">
        {tabs.map((t) => (
          <button key={t} className={t === tab ? "active" : ""} onClick={() => setTab(t)}>{t}</button>
        ))}
      </div>

      <div key={tab} className="fade-in">
        {tab === "Overview" && j && (
          <>
            {(status === "MSGW" || status === "LCKW") && <WaitingWhy job={job} />}
            {j.sql_statement_text && (
              <div className="callout">
                <h4>Running SQL ({String(j.sql_statement_status ?? "")})</h4>
                <pre className="code">{String(j.sql_statement_text)}</pre>
              </div>
            )}
            <RecordView record={j} groups={GROUPS} />
            {data?.notes.length ? <p className="muted small">{data.notes.join(" ")}</p> : null}
          </>
        )}
        {tab === "Overview" && !j && <p className="muted">No attributes available.</p>}
        {tab === "AI analysis" && <AiPanel scope={{ type: "job", job }} title="AI analysis of this job" hint="Gemini reads the status, job log, locks, call stack and SQL, and suggests why it is stuck or slow." askLabel="Ask about this job, for example: why is it in MSGW?" />}
        {tab === "Job log" && <LogTab job={job} />}
        {tab === "History log" && <HistoryTab job={job} />}
        {tab === "Locks" && (
          <TableTab path="/jobs/locks" job={job} empty="This job holds no locks" onRow={(r) => r.object_type === "*FILE" && open("file", String(r.object_library), String(r.object_name))} />
        )}
        {tab === "Open files" && <TableTab path="/jobs/open-files" job={job} empty="No open files" onRow={(r) => open("file", String(r.library_name), String(r.file_name))} />}
        {tab === "Call stack" && <TableTab path="/jobs/stack" job={job} empty="No call stack available" expandable />}
        {tab === "SQL" && j && <pre className="code big">{String(j.sql_statement_text)}</pre>}
      </div>
    </>
  );
}
