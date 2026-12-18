import { NavLink, Navigate, Route, Routes, useLocation } from "react-router-dom";
import Dashboard from "./pages/Dashboard";
import Impact from "./pages/Impact";
import Analysis, { ANALYSIS_PREFETCH } from "./pages/Analysis";
import FluidBackground from "./components/FluidBackground";
import DetailHost from "./details/DetailHost";
import { AnimatedNumber, Segments } from "./components/viz";
import { SummaryProvider, healthScore, num, useSummary } from "./summary";
import { useFetching } from "./api";
import { AuthProvider, useAuth } from "./auth";
import Login from "./pages/Login";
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

function UserChip() {
  const { session, logout } = useAuth();
  if (!session?.authenticated) return null;
  const demo = session.mode === "demo";
  return (
    <div className="userchip">
      <span className={`badge ${demo ? "" : "ro"}`}>{demo ? "Sample data" : "Read only"}</span>
      {session.ai_enabled && <span className="badge ai">AI on</span>}
      <span className="who">{demo ? "Demo" : `${session.user}@${session.host}`}</span>
      <button className="ghost" onClick={() => logout()}>Sign out</button>
    </div>
  );
}

function Shell() {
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
      <div className="app">
        <header>
          <div className="brand">
            <h1>IBM i Monitor</h1>
            <div className="brand-sub">
              <span className="live-dot" /> Live system insight
            </div>
          </div>
          <svg className="hdr-line" viewBox="0 0 1000 60" preserveAspectRatio="none" aria-hidden>
            <path d="M0 58 H610 L664 6 H1000" pathLength={1} />
          </svg>
          <div className="hdr-right">
            <UserChip />
            <KpiStrip />
          </div>
        </header>
        <nav className="mainnav">
          <NavLink to="/dashboard">System dashboard</NavLink>
          <NavLink to="/analysis" onMouseEnter={ANALYSIS_PREFETCH}>Deep analysis</NavLink>
          <NavLink to="/impact">Impact analysis</NavLink>
        </nav>
        <DetailHost />
        <main key={loc.pathname}>
          <Routes>
            <Route path="/" element={<Navigate to="/dashboard" replace />} />
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/analysis" element={<Analysis />} />
            <Route path="/impact" element={<Impact />} />
          </Routes>
        </main>
      </div>
    </>
  );
}

/** Sign-in first. Nothing else loads (or is cached) until someone has signed in. */
function Gate() {
  const { session } = useAuth();
  return (
    <>
      <FluidBackground />
      {session === null ? (
        <div className="boot"><i /><i /><i /></div>
      ) : session.authenticated ? (
        <SummaryProvider key={`${session.mode}:${session.user}:${session.host}`}>
          <Shell />
        </SummaryProvider>
      ) : (
        <Login />
      )}
    </>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <Gate />
    </AuthProvider>
  );
}
