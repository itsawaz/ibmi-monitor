import { useEffect, useRef, useState } from "react";
import { useDetail } from "../detail";
import { FileDetailView, ObjectMode, ProgramMode } from "../pages/Impact";
import JobDetail from "./JobDetail";
import { JobQueueDetail, OutQueueDetail, ScheduleDetail, SubsystemDetail } from "./Entities";

const TITLES: Record<string, string> = {
  job: "Job", sbs: "Subsystem", jobq: "Job queue", outq: "Output queue", sched: "Schedule entry",
  file: "File", prog: "Program", obj: "Object",
};

/** Slide-over that shows the detail of whatever the URL points at. Opening another item keeps a trail for Back. */
export default function DetailHost() {
  const { raw, kind, args, openRaw, close } = useDetail();
  const [trail, setTrail] = useState<string[]>([]);
  const prev = useRef<string | null>(null);
  const goingBack = useRef(false);

  useEffect(() => {
    const before = prev.current;
    if (raw === null) setTrail([]);
    else if (before && before !== raw && !goingBack.current) setTrail((t) => [...t, before]);
    goingBack.current = false;
    prev.current = raw;
  }, [raw]);

  useEffect(() => {
    if (!raw) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && close();
    window.addEventListener("keydown", onKey);
    document.body.classList.add("no-scroll");
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.classList.remove("no-scroll");
    };
  }, [raw]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!raw || !kind) return null;
  const [a = "", b = "", c = ""] = args;
  const back = () => {
    const p = trail[trail.length - 1];
    if (p) {
      goingBack.current = true;
      setTrail((t) => t.slice(0, -1));
      openRaw(p, true);
    }
  };

  return (
    <div className="drawer-wrap">
      <div className="scrim" onClick={close} />
      <aside className="drawer" role="dialog" aria-label={TITLES[kind]}>
        <div className="drawer-bar">
          <button className="ghost" onClick={back} disabled={trail.length === 0}>← Back</button>
          <span className="drawer-kind">{TITLES[kind] ?? kind}</span>
          <button className="ghost" onClick={() => navigator.clipboard?.writeText(window.location.href)} title="Copy a link to this view">Copy link</button>
          <button className="ghost" onClick={close} aria-label="Close">✕</button>
        </div>
        <div className="drawer-body" key={raw}>
          {kind === "job" && <JobDetail job={a} />}
          {kind === "sbs" && <SubsystemDetail name={a} library={b || "QSYS"} />}
          {kind === "jobq" && <JobQueueDetail name={a} library={b} />}
          {kind === "outq" && <OutQueueDetail name={a} library={b} />}
          {kind === "sched" && <ScheduleDetail entry={a} />}
          {kind === "file" && <FileDetailView library={a} name={b} />}
          {kind === "prog" && <ProgramMode q={{ name: b, library: a }} />}
          {kind === "obj" && <ObjectMode q={{ name: b, library: a }} type={c} />}
        </div>
      </aside>
    </div>
  );
}
