import { useRef, type CSSProperties, type MouseEvent, type ReactNode } from "react";

/** Glass panel. A soft spotlight follows the pointer, and panels rise in with a stagger. */
export function Panel({
  title,
  children,
  right,
  delay = 0,
  className = "",
  hint,
}: {
  title: string;
  children: ReactNode;
  right?: ReactNode;
  delay?: number;
  className?: string;
  hint?: string;
}) {
  const ref = useRef<HTMLElement>(null);
  const onMove = (e: MouseEvent) => {
    const el = ref.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    el.style.setProperty("--mx", `${e.clientX - r.left}px`);
    el.style.setProperty("--my", `${e.clientY - r.top}px`);
  };
  return (
    <section ref={ref} onMouseMove={onMove} className={`panel ${className}`} style={{ "--d": delay } as CSSProperties}>
      <div className="panel-head">
        <h3>{title}</h3>
        {right}
      </div>
      {hint && <p className="hint">{hint}</p>}
      {children}
    </section>
  );
}

export function Bar({ pct, level }: { pct: number; level?: "ok" | "warn" | "bad" }) {
  return (
    <div className="bar">
      <div className={`bar-fill ${level ?? ""}`} style={{ width: `${Math.max(0, Math.min(100, pct))}%` }} />
    </div>
  );
}

export const Err = ({ msg }: { msg: string | null }) => (msg ? <div className="error">{msg}</div> : null);

/** Shimmering placeholder rows instead of a spinner, so the layout does not jump when data arrives. */
export const Loading = ({ text = "Loading", rows = 5 }: { text?: string; rows?: number }) => (
  <div className="skeleton" aria-busy="true" aria-label={text}>
    {Array.from({ length: rows }, (_, i) => (
      <i key={i} style={{ width: `${96 - ((i * 13) % 38)}%`, animationDelay: `${i * 90}ms` }} />
    ))}
    <span>{text}</span>
  </div>
);
