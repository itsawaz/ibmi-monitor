import { useState, type ReactNode } from "react";
import { usePoll, type Row } from "../api";
import { useDetail } from "../detail";
import AiPanel from "./AiPanel";
import DataTable from "./DataTable";
import { Err, Loading, Panel } from "./ui";
import { DotColumns } from "./viz";

export interface Kpi { label: string; value: string | number; unit: string; level: "ok" | "warn" | "bad" | null }
export interface Check { status: "ok" | "warn" | "fail" | "info"; title: string; detail: string; recommendation: string }
export interface Tbl { key: string; title: string; hint: string; rows: Row[]; link: { kind: string; field: string; second?: string } | null }
export interface Mod { module: string; title: string; kpis: Kpi[]; checks: Check[]; tables: Tbl[]; warnings: string[] }

const ORDER = { fail: 0, warn: 1, info: 2, ok: 3 } as const;
const LABEL = { fail: "Action", warn: "Watch", info: "Note", ok: "OK" } as const;

export const statusOf = (m: Mod) => (m.checks.some((c) => c.status === "fail") ? "fail" : m.checks.some((c) => c.status === "warn") ? "warn" : "ok");

function Bar({ v, max = 100 }: { v: number; max?: number }) {
  const pct = Math.max(0, Math.min(100, (v / max) * 100));
  return (
    <span className="inlinebar">
      <i><b style={{ width: `${pct}%`, background: pct > 85 ? "var(--bad)" : pct > 65 ? "var(--warn)" : undefined }} /></i>
      {Number.isInteger(v) ? v : v.toFixed(1)}%
    </span>
  );
}

const barFormat = (v: string | number | null) => (v === null ? "" : <Bar v={Number(v)} />);
const FORMATS = { percent_used: barFormat, elapsed_percent_busy: barFormat, ssd_life_remaining: barFormat };

function Checks({ checks }: { checks: Check[] }) {
  const [open, setOpen] = useState<number | null>(null);
  const sorted = [...checks].sort((a, b) => ORDER[a.status] - ORDER[b.status]);
  const need = checks.filter((c) => c.status === "fail").length, watch = checks.filter((c) => c.status === "warn").length;
  return (
    <Panel title="Checks" delay={1} right={<span className="muted small">{need} need action · {watch} to watch · {checks.filter((c) => c.status === "ok").length} fine</span>}>
      <div className="checks">
        {sorted.map((c, i) => (
          <div key={i} className={`check-row ${c.status} ${open === i ? "open" : ""}`} style={{ animationDelay: `${Math.min(i, 14) * 30}ms` }}>
            <button onClick={() => setOpen(open === i ? null : i)} disabled={!c.detail && !c.recommendation}>
              <i className="dot" />
              <em>{LABEL[c.status]}</em>
              <span>{c.title}</span>
            </button>
            {open === i && (
              <div className="check-body">
                {c.detail && <p>{c.detail}</p>}
                {c.recommendation && <p className="rec"><b>What to do:</b> {c.recommendation}</p>}
              </div>
            )}
          </div>
        ))}
        {sorted.length === 0 && <p className="muted">No checks could be run.</p>}
      </div>
    </Panel>
  );
}

export default function ModuleView({ module, params = {}, extra }: { module: string; params?: Record<string, string>; extra?: ReactNode }) {
  const { data, error, loading, refreshing, reload } = usePoll<Mod>(`/analysis/${module}`, params, 0);
  const { open } = useDetail();

  if (loading) return <Loading text={module === "messages" ? "Reading the history log (10 to 30 s on a busy system)" : "Analysing"} rows={7} />;
  if (error) return <Err msg={error} />;
  if (!data) return null;

  const pick = (t: Tbl) => (r: Row) => {
    if (!t.link) return;
    const v = r[t.link.field];
    if (v === null || v === undefined) return;
    if (t.link.kind === "job") open("job", String(v));
    else if (t.link.kind === "sched") open("sched", String(v));
    else if (t.link.kind === "jobq" || t.link.kind === "outq") open(t.link.kind, String(v), String(r[t.link.second ?? ""] ?? ""));
  };

  return (
    <>
      <div className="module-bar">
        <h2>{data.title}</h2>
        <button className="ghost" onClick={reload}>{refreshing ? "Updating…" : "Re-run"}</button>
      </div>
      {data.warnings.map((w, i) => <div key={i} className="note">{w}</div>)}
      <div className="kpi-grid">
        {data.kpis.map((k) => (
          <div key={k.label} className={`kpi-tile ${k.level ?? ""}`}>
            <b>{typeof k.value === "number" ? k.value.toLocaleString() : k.value}<small>{k.unit}</small></b>
            <span>{k.label}</span>
          </div>
        ))}
      </div>
      {extra}
      <AiPanel scope={{ type: "module", name: module, library: params.library }} title={`AI explanation: ${data.title.toLowerCase()}`} askLabel="Ask about this area, for example: what should I fix first?" />
      <Checks checks={data.checks} />
      {data.tables.filter((t) => t.rows.length > 0).map((t, i) => (
        <Panel key={t.key} title={t.title} hint={t.hint || undefined} delay={2 + Math.min(i, 4)}>
          {t.key === "hourly" && (
            <DotColumns items={t.rows.map((r) => ({ label: `${String(r.hour_of_day).padStart(2, "0")}h`, value: Number(r.messages), bad: false }))} maxDots={14} />
          )}
          <DataTable rows={t.rows} filterable={t.rows.length > 8} onRowClick={t.link ? pick(t) : undefined} expandable={!t.link} formats={FORMATS} exportName={`${module}-${t.key}`} maxHeight={380} />
        </Panel>
      ))}
    </>
  );
}
