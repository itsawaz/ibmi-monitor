import { useEffect, useRef, useState, type CSSProperties } from "react";

/* ------------------------------------------------------------------ helpers */

const C_LOW = [109, 61, 32];
const C_HIGH = [246, 217, 187];
const R_LOW = [120, 30, 28];
const R_HIGH = [255, 140, 120];

export function lerpColor(t: number, red = false) {
  const a = red ? R_LOW : C_LOW;
  const b = red ? R_HIGH : C_HIGH;
  const k = Math.max(0, Math.min(1, t));
  return `rgb(${a.map((v, i) => Math.round(v + (b[i] - v) * k)).join(",")})`;
}

/* ------------------------------------------------------------------ count-up */

export function AnimatedNumber({ value, decimals = 0, duration = 900 }: { value: number; decimals?: number; duration?: number }) {
  const [shown, setShown] = useState(0);
  const from = useRef(0);
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setShown(value);
      from.current = value;
      return;
    }
    const start = performance.now();
    const a = from.current;
    let raf = 0;
    const tick = (t: number) => {
      const p = Math.min(1, (t - start) / duration);
      const v = a + (value - a) * (1 - Math.pow(1 - p, 3));
      from.current = v;
      setShown(v);
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value, duration]);
  return <>{shown.toLocaleString(undefined, { minimumFractionDigits: decimals, maximumFractionDigits: decimals })}</>;
}

/* ------------------------------------------------------------------ micro histogram */

export function BarSpark({ values, slots = 36, max, height = 38 }: { values: number[]; slots?: number; max?: number; height?: number }) {
  const m = max ?? Math.max(1, ...values);
  const padded: (number | null)[] = [...Array(Math.max(0, slots - values.length)).fill(null), ...values.slice(-slots)];
  return (
    <div className="spark" style={{ height }}>
      {padded.map((v, i) => (
        <i
          key={i}
          className={v === null ? "empty" : i === padded.length - 1 ? "last" : ""}
          style={{
            height: v === null ? 3 : `${Math.max(6, (v / m) * 100)}%`,
            animationDelay: `${i * 14}ms`,
            background: v === null ? undefined : lerpColor(0.3 + (v / m) * 0.7),
          }}
        />
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------ progress with target tick */

export function TargetBar({ pct, target, level }: { pct: number; target?: number; level?: "ok" | "warn" | "bad" }) {
  return (
    <div className="tbar">
      <div className={`tbar-fill ${level ?? ""}`} style={{ width: `${Math.max(1, Math.min(100, pct))}%` }} />
      {target !== undefined && <span className="tbar-target" style={{ left: `${target}%` }} />}
    </div>
  );
}

/* ------------------------------------------------------------------ small ring */

export function Ring({ pct, size = 46 }: { pct: number; size?: number }) {
  const r = size / 2 - 5;
  const len = 2 * Math.PI * r;
  const id = useRef(`rg${Math.random().toString(36).slice(2, 7)}`).current;
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="ring">
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#f6d9bb" />
          <stop offset="1" stopColor="#b46a3a" />
        </linearGradient>
      </defs>
      <circle cx={size / 2} cy={size / 2} r={r} className="ring-bg" />
      <circle
        cx={size / 2}
        cy={size / 2}
        r={r}
        className="ring-fg"
        stroke={`url(#${id})`}
        strokeDasharray={len}
        strokeDashoffset={len * (1 - Math.max(0, Math.min(100, pct)) / 100)}
        transform={`rotate(-90 ${size / 2} ${size / 2})`}
      />
    </svg>
  );
}

/* ------------------------------------------------------------------ semicircle gauge */

export function Gauge({ value, max = 5, decimals = 1, caption }: { value: number; max?: number; decimals?: number; caption: string }) {
  const pct = Math.max(0, Math.min(1, value / max));
  const len = Math.PI * 80;
  const ticks = Array.from({ length: 41 }, (_, i) => {
    const a = Math.PI * (1 - i / 40);
    const long = i % 5 === 0;
    const r1 = long ? 89 : 92;
    return { x1: 100 + r1 * Math.cos(a), y1: 100 - r1 * Math.sin(a), x2: 100 + 97 * Math.cos(a), y2: 100 - 97 * Math.sin(a), lit: i / 40 <= pct };
  });
  return (
    <div className="gauge">
      <svg viewBox="0 0 200 118">
        <defs>
          <linearGradient id="gaugeGrad" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0" stopColor="#ee6b5d" />
            <stop offset="0.45" stopColor="#e0a06a" />
            <stop offset="1" stopColor="#f6e6d0" />
          </linearGradient>
        </defs>
        {ticks.map((t, i) => (
          <line key={i} x1={t.x1} y1={t.y1} x2={t.x2} y2={t.y2} className={t.lit ? "tick lit" : "tick"} />
        ))}
        <path d="M 20 100 A 80 80 0 0 1 180 100" className="g-bg" />
        <path d="M 20 100 A 80 80 0 0 1 180 100" className="g-fg" stroke="url(#gaugeGrad)" strokeDasharray={len} strokeDashoffset={len * (1 - pct)} />
        <g style={{ transform: `rotate(${pct * 180}deg)`, transformOrigin: "100px 100px", transition: "transform 1.4s cubic-bezier(.2,.8,.2,1)" }}>
          <circle cx="20" cy="100" r="5.5" className="g-dot" />
          <circle cx="20" cy="100" r="11" className="g-halo" />
        </g>
      </svg>
      <div className="gauge-num">
        <b>
          <AnimatedNumber value={value} decimals={decimals} />
        </b>
        <span>{caption}</span>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ rising dot columns */

export interface DotItem {
  label: string;
  value: number;
  bad?: boolean;
}

export function DotColumns({ items, maxDots = 16, onPick }: { items: DotItem[]; maxDots?: number; onPick?: (label: string) => void }) {
  const max = Math.max(1, ...items.map((i) => i.value));
  return (
    <div className="dotcols">
      {items.map((it, c) => {
        const n = it.value === 0 ? 0 : Math.max(1, Math.round((it.value / max) * maxDots));
        return (
          <div key={it.label} className={`dotcol ${onPick ? "pick" : ""}`} title={`${it.label}: ${it.value}`} onClick={() => onPick?.(it.label)}>
            <div className="dotstack">
              {Array.from({ length: n }, (_, k) => (
                <i key={k} style={{ background: lerpColor((k + 1) / maxDots, it.bad), animationDelay: `${c * 70 + k * 28}ms` } as CSSProperties} />
              ))}
            </div>
            <em>{it.value.toLocaleString()}</em>
            <span className={it.bad ? "bad" : ""}>{it.label}</span>
          </div>
        );
      })}
    </div>
  );
}

/* ------------------------------------------------------------------ radial bars (radar) */

export interface RadialItem {
  name: string;
  value: number;
}

export function RadialBars({ items, centerLabel, onPick }: { items: RadialItem[]; centerLabel: string; onPick?: (name: string) => void }) {
  const [active, setActive] = useState<number | null>(null);
  const S = 560, C = S / 2, r0 = 118, maxL = 112;
  const n = Math.max(items.length, 1);
  const max = Math.max(1, ...items.map((i) => i.value));
  const total = items.reduce((a, b) => a + b.value, 0);
  const ranked = [...items].sort((a, b) => b.value - a.value).slice(0, 7).map((i) => i.name);
  const cur = active !== null ? items[active] : null;

  const wedge = (() => {
    const a = (46 * Math.PI) / 180;
    return `M ${C} ${C} L ${C} ${C - 262} A 262 262 0 0 1 ${C + 262 * Math.sin(a)} ${C - 262 * Math.cos(a)} Z`;
  })();

  return (
    <div className="radial">
      <svg viewBox={`0 0 ${S} ${S}`}>
        <defs>
          <radialGradient id="rbGrad" gradientUnits="userSpaceOnUse" cx={C} cy={C} r={r0 + maxL}>
            <stop offset="0.5" stopColor="#6d3d20" />
            <stop offset="0.8" stopColor="#e0a06a" />
            <stop offset="1" stopColor="#f6e6d0" />
          </radialGradient>
          <radialGradient id="sweepGrad" gradientUnits="userSpaceOnUse" cx={C} cy={C} r="262">
            <stop offset="0.2" stopColor="#e0a06a" stopOpacity="0" />
            <stop offset="1" stopColor="#e0a06a" stopOpacity="0.2" />
          </radialGradient>
        </defs>
        <circle cx={C} cy={C} r={r0 - 16} className="r-dots" />
        <circle cx={C} cy={C} r={r0 + maxL + 18} className="r-dots out" />
        <circle cx={C} cy={C} r={r0} className="r-ring" />
        <circle cx={C} cy={C} r={r0 + maxL / 2} className="r-ring faint" />
        <circle cx={C} cy={C} r={r0 + maxL} className="r-ring faint" />
        <path d={wedge} fill="url(#sweepGrad)" className="sweep" style={{ transformOrigin: `${C}px ${C}px` }} />
        {items.map((it, i) => {
          const ang = (i / n) * Math.PI * 2 - Math.PI / 2;
          const L = 14 + maxL * Math.sqrt(it.value / max) - (it.value === 0 ? 10 : 0);
          const cos = Math.cos(ang), sin = Math.sin(ang);
          const x1 = C + r0 * cos, y1 = C + r0 * sin, x2 = C + (r0 + L) * cos, y2 = C + (r0 + L) * sin;
          const lx = C + (r0 + L + 12) * cos, ly = C + (r0 + L + 12) * sin;
          return (
            <g key={it.name} onMouseEnter={() => setActive(i)} onMouseLeave={() => setActive(null)} onClick={() => onPick?.(it.name)} style={{ cursor: onPick ? "pointer" : undefined }}>
              <line x1={x1} y1={y1} x2={x2} y2={y2} className={`rbar ${active === i ? "on" : ""}`} stroke="url(#rbGrad)" style={{ animationDelay: `${i * 35}ms`, transformOrigin: `${C}px ${C}px` }} />
              <circle cx={x2} cy={y2} r={active === i ? 4.5 : 2.6} className="rcap" />
              {ranked.includes(it.name) && (
                <text x={lx} y={ly} className="rlabel" textAnchor={cos > 0.25 ? "start" : cos < -0.25 ? "end" : "middle"} dominantBaseline="middle">
                  {it.name}
                </text>
              )}
              <line x1={x1} y1={y1} x2={x2} y2={y2} className="rhit" />
            </g>
          );
        })}
      </svg>
      <div className="radial-center">
        <b>
          <AnimatedNumber value={cur ? cur.value : total} />
        </b>
        <span>{cur ? cur.name : centerLabel}</span>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ segmented score (1-5) */

export function Segments({ score }: { score: number }) {
  return (
    <div className="segments" title={`Health ${score.toFixed(1)} / 5`}>
      {[1, 2, 3, 4, 5].map((n) => (
        <i key={n} className={n <= Math.round(score) ? "on" : ""} style={{ animationDelay: `${n * 90}ms` }}>
          {n}
        </i>
      ))}
    </div>
  );
}
