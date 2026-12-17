import { useMemo } from "react";
import { prefetch, usePoll, type Row } from "../api";
import DataTable from "../components/DataTable";
import RecordView from "../components/RecordView";
import { Err, Loading, Panel } from "../components/ui";
import { useDetail } from "../detail";
import { fmtDuration, StatusChip } from "../format";

export const JOB_COLS = ["job_name", "authorization_name", "subsystem", "job_type", "function", "job_status", "cpu_time", "temporary_storage", "total_disk_io_count", "thread_count", "run_priority", "pool_name"];
export const jobFormats = { cpu_time: (v: string | number | null) => (v === null ? "" : fmtDuration(Number(v))) };

function Head({ title, status, sub }: { title: string; status?: string | null; sub?: string }) {
  return (
    <div className="d-head">
      <div>
        <h2>{title}</h2>
        <div className="d-sub">
          {status && <StatusChip value={status} />}
          {sub && <span>{sub}</span>}
        </div>
      </div>
    </div>
  );
}

export function StatusBreakdown({ rows }: { rows: Row[] }) {
  const counts = useMemo(() => {
    const m = new Map<string, number>();
    rows.forEach((r) => m.set(String(r.job_status), (m.get(String(r.job_status)) ?? 0) + 1));
    return [...m.entries()].sort((a, b) => b[1] - a[1]);
  }, [rows]);
  return (
    <div className="chips">
      {counts.map(([s, n]) => (
        <span key={s} className="chip"><StatusChip value={s} /> {n}</span>
      ))}
    </div>
  );
}

export function SubsystemDetail({ name, library }: { name: string; library: string }) {
  const { data, error, loading } = usePoll<{ info: Row | null; pools: Row[]; jobs: Row[]; warnings: string[] }>("/dashboard/subsystems/detail", { name, library }, 15000);
  const { open } = useDetail();
  if (loading) return <Loading />;
  if (error) return <Err msg={error} />;
  if (!data?.info) return <p className="muted">Subsystem {library}/{name} not found.</p>;
  return (
    <>
      <Head title={`${library}/${name}`} status={String(data.info.status)} sub={String(data.info.text_description ?? "")} />
      <Panel title="Jobs in this subsystem" hint="Click a job to see its attributes, job log, locks and call stack.">
        <DataTable rows={data.jobs} columns={JOB_COLS} accent="job_name" formats={jobFormats} exportName={`subsystem-${name}-jobs`}
          facets={["job_status", "job_type", "authorization_name"]} onRowClick={(r) => open("job", String(r.job_name))}
          onRowHover={(r) => prefetch("/jobs/info", { job: String(r.job_name) }, 30000)} />
      </Panel>
      <Panel title="Storage pools"><DataTable rows={data.pools} filterable={false} empty="No pool information" expandable /></Panel>
      <Panel title="Subsystem description"><RecordView record={data.info} /></Panel>
      {data.warnings.map((w, i) => <div key={i} className="error small">{w}</div>)}
    </>
  );
}

export function JobQueueDetail({ name, library }: { name: string; library: string }) {
  const { data, error, loading } = usePoll<{ info: Row | null; jobs: Row[]; warnings: string[] }>("/dashboard/job-queues/detail", { name, library }, 15000);
  const { open } = useDetail();
  if (loading) return <Loading />;
  if (error) return <Err msg={error} />;
  if (!data?.info) return <p className="muted">Job queue {library}/{name} not found.</p>;
  const i = data.info;
  return (
    <>
      <Head title={`${library}/${name}`} status={String(i.job_queue_status)} sub={`${i.number_of_jobs} jobs · subsystem ${i.subsystem_name || "none attached"}`} />
      <Panel title="Jobs waiting on this queue" hint="Only jobs your profile may see are listed. A held queue or a missing subsystem is the usual reason jobs do not start.">
        <DataTable rows={data.jobs} empty="No visible jobs on this queue" accent="job_name" exportName={`jobq-${name}`} onRowClick={(r) => open("job", String(r.job_name))} />
      </Panel>
      <Panel title="Queue attributes"><RecordView record={i} /></Panel>
      {data.warnings.map((w, k) => <div key={k} className="error small">{w}</div>)}
    </>
  );
}

export function OutQueueDetail({ name, library }: { name: string; library: string }) {
  const { data, error, loading } = usePoll<{ info: Row | null; entries: Row[]; warnings: string[] }>("/dashboard/output-queues/detail", { name, library }, 20000);
  const { open } = useDetail();
  if (loading) return <Loading />;
  if (error) return <Err msg={error} />;
  if (!data?.info) return <p className="muted">Output queue {library}/{name} not found.</p>;
  const i = data.info;
  return (
    <>
      <Head title={`${library}/${name}`} status={String(i.output_queue_status)} sub={`${i.number_of_files} spooled files · ${i.number_of_writers} writers`} />
      <Panel title="Spooled files (first 300)" hint="Click a row to open the job that created the spooled file.">
        <DataTable rows={data.entries} empty="No spooled files visible" accent="spooled_file_name" exportName={`outq-${name}`} onRowClick={(r) => r.job_name && open("job", String(r.job_name))} />
      </Panel>
      <Panel title="Queue attributes"><RecordView record={i} /></Panel>
      {data.warnings.map((w, k) => <div key={k} className="error small">{w}</div>)}
    </>
  );
}

export function ScheduleDetail({ entry }: { entry: string }) {
  const { data, error, loading } = usePoll<{ rows: Row[] }>("/schedule", {}, 0);
  const { open } = useDetail();
  if (loading) return <Loading />;
  if (error) return <Err msg={error} />;
  const r = data?.rows.find((x) => String(x.scheduled_job_entry_number) === entry);
  if (!r) return <p className="muted">Schedule entry {entry} not found.</p>;
  return (
    <>
      <Head title={`${r.scheduled_job_name} (entry ${r.scheduled_job_entry_number})`} status={String(r.status)} sub={`${r.frequency ?? ""} ${r.scheduled_time ?? ""} · next ${r.next_submission_date ?? "-"}`} />
      {r.command_string && (
        <div className="callout">
          <h4>Command</h4>
          <pre className="code">{String(r.command_string)}</pre>
        </div>
      )}
      <div className="row tight">
        {r.job_queue_name && <button className="ghost" onClick={() => open("jobq", String(r.job_queue_name), String(r.job_queue_library_name))}>Open job queue {String(r.job_queue_name)}</button>}
        {r.last_successful_submission_job && <button className="ghost" onClick={() => open("job", String(r.last_successful_submission_job))}>Open last submitted job</button>}
      </div>
      <RecordView record={r} />
    </>
  );
}
