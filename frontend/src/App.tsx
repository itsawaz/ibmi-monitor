import { NavLink, Navigate, Route, Routes, useLocation } from "react-router-dom";
import Dashboard from "./pages/Dashboard";
import Impact from "./pages/Impact";
import FluidBackground from "./components/FluidBackground";
import DetailHost from "./details/DetailHost";
import { AnimatedNumber, Segments } from "./components/viz";
import { SummaryProvider, healthScore, num, useSummary } from "./summary";
import { useFetching, usePoll } from "./api";
import { TAB_PREFETCH } from "./pages/Dashboard";
import { useEffect } from "react";

function KpiStrip() {
  const { data } = useSummary();
  const s = data?.system;
  const score = healthScore(s ?? null, data?.msgw_jobs.length ?? 0);
  return (
    <div className="kpis">
      <div>
        <b>{s ? <AnimatedNumber value={num(s.total_jobs_in_system)} /> : "–"}</b>
        <span>Total jobs</span>
      </div>
      <div>
        <b>{s ? <AnimatedNumber value={num(s.active_jobs_in_system)} /> : "–"}</b>
        <span>Active jobs</span>
      </div>
      <div>
        <b>{s ? <AnimatedNumber value={num(s.configured_cpus)} /> : "–"}</b>
        <span>CPUs</span>
      </div>
      <div>
        {s ? <Segments score={score} /> : <b>–</b>}
        <span>Health</span>
      </div>
    </div>
  );
}

function Shell() {
  const { data: health } = usePoll<{ ok: boolean; mock_mode: boolean }>("/health", {}, 0);
  const loc = useLocation();
  const fetching = useFetching();

  // Warm the other screens a moment after start-up, one at a time, so tabs open instantly.
  useEffect(() => {
    const names = ["jobs", "subsystems", "jobqueues", "outqueues", "schedule", "system"];
    const timers = names.map((n, i) => window.setTimeout(() => TAB_PREFETCH[n]?.(), 1200 + i * 600));
    return () => timers.forEach(clearTimeout);
  }, []);

  return (
    <>
      <div className={`topbar ${fetching ? "on" : ""}`} aria-hidden />
      <FluidBackground />
      <div className="app">
        <header>
          <div className="brand">
            <h1>IBM i Monitor</h1>
            <div className="brand-sub">
              <span className="live-dot" /> Live system insight
              {health?.mock_mode && <em className="badge">Sample data</em>}
              <em className="badge ro">Read only</em>
            </div>
          </div>
          <svg className="hdr-line" viewBox="0 0 1000 60" preserveAspectRatio="none" aria-hidden>
            <path d="M0 58 H610 L664 6 H1000" pathLength={1} />
          </svg>
          <KpiStrip />
        </header>
        <nav className="mainnav">
          <NavLink to="/dashboard">System dashboard</NavLink>
          <NavLink to="/impact">Impact analysis</NavLink>
        </nav>
        <DetailHost />
        <main key={loc.pathname}>
          <Routes>
            <Route path="/" element={<Navigate to="/dashboard" replace />} />
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/impact" element={<Impact />} />
          </Routes>
        </main>
      </div>
    </>
  );
}

export default function App() {
  return (
    <SummaryProvider>
      <Shell />
    </SummaryProvider>
  );
}
