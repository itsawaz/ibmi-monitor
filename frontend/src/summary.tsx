import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { usePoll, type Row } from "./api";

export interface Summary {
  system: Record<string, number | string | null> | null;
  job_status_counts: Row[];
  msgw_jobs: Row[];
  top_cpu_jobs: Row[];
  asp: Row[];
  errors: Record<string, string>;
}

export const num = (v: unknown) => (typeof v === "number" ? v : Number(v ?? 0));

/** elapsed_cpu_used is the live figure. average_cpu_utilization stays 0 unless statistics were reset. */
export const cpuOf = (s: Summary["system"]) => num(s?.elapsed_cpu_used ?? s?.average_cpu_utilization);

/** 1-5 score from CPU, ASP usage and jobs waiting on a message. */
export function healthScore(s: Summary["system"], msgw: number) {
  if (!s) return 0;
  const cpuPenalty = Math.max(0, (cpuOf(s) - 60) / 40) * 2;
  const aspPenalty = Math.max(0, (num(s.system_asp_used) - 75) / 25) * 2;
  const msgwPenalty = Math.min(1.5, msgw * 0.3);
  return Math.round(Math.max(1, Math.min(5, 5 - cpuPenalty - aspPenalty - msgwPenalty)) * 10) / 10;
}

interface History {
  cpu: number[];
  asp: number[];
  active: number[];
  msgw: number[];
}

interface Ctx {
  data: Summary | null;
  error: string | null;
  updated: Date | null;
  hist: History;
}

const Ctx = createContext<Ctx>({ data: null, error: null, updated: null, hist: { cpu: [], asp: [], active: [], msgw: [] } });
export const useSummary = () => useContext(Ctx);

export function SummaryProvider({ children }: { children: ReactNode }) {
  const { data, error, updated } = usePoll<Summary>("/dashboard/summary", {}, 15000);
  const [hist, setHist] = useState<History>({ cpu: [], asp: [], active: [], msgw: [] });

  useEffect(() => {
    if (!data?.system) return;
    const push = (a: number[], v: number) => [...a, v].slice(-36);
    setHist((h) => ({
      cpu: push(h.cpu, cpuOf(data.system)),
      asp: push(h.asp, num(data.system?.system_asp_used)),
      active: push(h.active, num(data.system?.active_jobs_in_system)),
      msgw: push(h.msgw, data.msgw_jobs.length),
    }));
  }, [updated]); // eslint-disable-line react-hooks/exhaustive-deps

  return <Ctx.Provider value={{ data, error, updated, hist }}>{children}</Ctx.Provider>;
}
