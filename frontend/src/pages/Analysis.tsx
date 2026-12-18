import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { prefetch, useDebounced, usePoll } from "../api";
import ModuleView, { statusOf, type Mod } from "../components/ModuleView";
import ReportPanel from "../components/ReportPanel";
import { Loading, Panel } from "../components/ui";
import { AnimatedNumber } from "../components/viz";

const AREAS: [string, string, string][] = [
  ["workload", "Workload", "Jobs, waits, long batch runs, heavy users and clients"],
  ["storage", "Storage", "Disk, memory pools, temporary storage, largest tables"],
  ["database", "Database", "Index advice, unused indexes, deleted rows, journals"],
  ["security", "Security", "Security values and user profiles"],
  ["network", "Network", "Listening services and connections"],
  ["reliability", "Reliability", "Schedule, job queues, subsystems, spooled output"],
  ["messages", "Messages", "History log trends and the noisiest errors"],
];
const SCOPED = new Set(["storage", "database"]);
const LABEL = { fail: "Action", warn: "Watch", ok: "OK" } as const;

export const ANALYSIS_PREFETCH = () => {
  ["profile", "workload", "storage", "database", "security", "network", "reliability"].forEach((m) => prefetch(`/analysis/${m}`, {}, 60000));
};

function ScoreCard({ module, title, blurb, params, onOpen }: { module: string; title: string; blurb: string; params: Record<string, string>; onOpen: () => void }) {
  const { data, error } = usePoll<Mod>(`/analysis/${module}`, SCOPED.has(module) ? params : {}, 0);
  const status = data ? statusOf(data) : null;
  const worst = data?.checks.filter((c) => c.status === "fail" || c.status === "warn").slice(0, 2) ?? [];
  return (
    <button className={`scorecard ${status ?? "loading"}`} onClick={onOpen}>
      <div className="sc-top">
        <h4>{title}</h4>
        {status && <span className={`sc-pill ${status}`}>{LABEL[status]}</span>}
      </div>
      {!data && !error && <><div className="sc-skel" /><div className="sc-skel short" /><small className="muted">{module === "messages" ? "Reading the history log…" : "Analysing…"}</small></>}
      {error && <small className="muted">{error.slice(0, 90)}</small>}
      {data && (
        <>
          <div className="sc-counts">
            <span className="fail"><b><AnimatedNumber value={data.checks.filter((c) => c.status === "fail").length} /></b> action</span>
            <span className="warn"><b><AnimatedNumber value={data.checks.filter((c) => c.status === "warn").length} /></b> watch</span>
            <span className="ok"><b><AnimatedNumber value={data.checks.filter((c) => c.status === "ok").length} /></b> fine</span>
          </div>
          <ul>{worst.length ? worst.map((c, i) => <li key={i}>{c.title}</li>) : <li className="muted">{blurb}</li>}</ul>
        </>
      )}
    </button>
  );
}

export default function Analysis() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("area") ?? "summary";
  const [lib, setLib] = useState(params.get("library") ?? "");
  const library = useDebounced(lib.trim(), 500);
  const profile = usePoll<Mod>("/analysis/profile", {}, 0);
  const go = (area: string) =>
    setParams((p) => {
      const n = new URLSearchParams(p);
      n.set("area", area);
      return n;
    });

  return (
    <>
      <div className="tabs">
        <button className={tab === "summary" ? "active" : ""} onClick={() => go("summary")}>Summary and report</button>
        {AREAS.map(([k, name]) => (
          <button key={k} className={tab === k ? "active" : ""} onClick={() => go(k)} onMouseEnter={() => prefetch(`/analysis/${k}`, SCOPED.has(k) ? { library } : {}, 60000)}>{name}</button>
        ))}
      </div>

      <div className="scope-row">
        <label>
          <span>Libraries for storage and database</span>
          <input value={lib} onChange={(e) => setLib(e.target.value)} placeholder="your own libraries (try PRODDTA or MY*)" />
        </label>
        <small className="muted">The other areas always look at the whole system.</small>
      </div>

      <div key={tab + library} className="fade-in">
        {tab === "summary" && (
          <>
            {profile.data && (
              <div className="kpi-grid">
                {profile.data.kpis.map((k) => (
                  <div key={k.label} className={`kpi-tile ${k.level ?? ""}`}>
                    <b>{typeof k.value === "number" ? k.value.toLocaleString() : k.value}<small>{k.unit}</small></b>
                    <span>{k.label}</span>
                  </div>
                ))}
              </div>
            )}
            <ReportPanel library={library} />
            <Panel title="Scorecard" delay={1} hint="Every area is checked with fixed rules on live data. Click one for the evidence, tables and an AI explanation.">
              <div className="scorecards">
                {AREAS.map(([k, name, blurb]) => (
                  <ScoreCard key={k} module={k} title={name} blurb={blurb} params={{ library }} onOpen={() => go(k)} />
                ))}
              </div>
            </Panel>
          </>
        )}
        {tab !== "summary" && AREAS.some(([k]) => k === tab) && <ModuleView module={tab} params={SCOPED.has(tab) ? { library } : {}} />}
        {tab !== "summary" && !AREAS.some(([k]) => k === tab) && <Loading />}
      </div>
    </>
  );
}
