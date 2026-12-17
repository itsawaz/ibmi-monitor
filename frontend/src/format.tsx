import type { ReactNode } from "react";

export const fmtNum = (n: number, d = 0) => n.toLocaleString(undefined, { maximumFractionDigits: d });

/** ACTIVE_JOB_INFO CPU_TIME is in milliseconds. */
export function fmtDuration(ms: number) {
  const s = Math.floor(ms / 1000);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  if (h >= 24) return `${Math.floor(h / 24)}d ${h % 24}h`;
  if (h) return `${h}h ${m}m`;
  if (m) return `${m}m ${sec}s`;
  return `${(ms / 1000).toFixed(1)}s`;
}

/** Columns whose numbers are identifiers, not quantities, so they get no thousands separators. */
const ID_COL = /(^|_)(id|number|ccsid|position|port|key|entry|no|pid|unit|asp|pool_id|handle)($|_)|ordinal/i;
export const isIdColumn = (c: string) => ID_COL.test(c);

const STATUS_COLS = new Set(["job_status", "status", "job_queue_status", "output_queue_status", "writer_job_status", "lock_status"]);
export const isStatusColumn = (c: string) => STATUS_COLS.has(c);

const BAD = new Set(["MSGW", "ENDED", "*ENDED", "FAILED"]);
const WARN = new Set(["LCKW", "HELD", "*HLD", "DSC", "ENDING", "RLS", "*HELD", "SIGW"]);
const OK = new Set(["RUN", "ACTIVE", "RELEASED", "SCHEDULED", "STARTED", "OPERATIONAL", "RDY", "*JOBQ"]);

export function StatusChip({ value }: { value: string | number | null }) {
  const v = String(value ?? "").toUpperCase();
  if (!v) return null;
  const cls = BAD.has(v) ? "bad" : WARN.has(v) ? "warn" : OK.has(v) ? "ok" : "dim";
  return <span className={`schip ${cls}`}>{v}</span>;
}

export function Severity({ value }: { value: number | null }) {
  const v = Number(value ?? 0);
  const cls = v >= 60 ? "bad" : v >= 30 ? "warn" : v >= 10 ? "mid" : "low";
  return <span className={`sev ${cls}`}>{v}</span>;
}

export function renderCell(col: string, value: string | number | null): ReactNode {
  if (value === null || value === undefined) return "";
  if (isStatusColumn(col)) return <StatusChip value={value} />;
  if (typeof value === "number" && !isIdColumn(col) && Math.abs(value) >= 1000) return fmtNum(value);
  return value;
}

export function toCsv(rows: Record<string, unknown>[], cols: string[]) {
  const esc = (v: unknown) => {
    const s = v === null || v === undefined ? "" : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return [cols.join(","), ...rows.map((r) => cols.map((c) => esc(r[c])).join(","))].join("\n");
}

export function download(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}
