import { useMemo, useState } from "react";

export interface GraphGroup {
  key: string;
  label: string;
  items: string[];
}

const COLORS = ["#f6d9bb", "#e0a06a", "#c97f4b", "#9fb4c4", "#d8c3a5", "#b46a3a", "#8fa8a0"];
const MAX_PER_GROUP = 28;

/** Radial dependency map: the analysed object in the middle, everything that depends on it around it. */
export default function ImpactGraph({ center, sub, groups, onPick }: { center: string; sub?: string; groups: GraphGroup[]; onPick?: (groupKey: string, label: string) => void }) {
  const [hover, setHover] = useState<{ label: string; group: string; color: string } | null>(null);
  const W = 920, H = 560, cx = W / 2, cy = H / 2;

  const laid = useMemo(() => {
    const active = groups.filter((g) => g.items.length > 0);
    const weights = active.map((g) => Math.sqrt(Math.min(g.items.length, MAX_PER_GROUP)) + 1.4);
    const sum = weights.reduce((a, b) => a + b, 0) || 1;
    let start = -Math.PI / 2;
    let idx = 0;
    return active.map((g, gi) => {
      const span = (weights[gi] / sum) * Math.PI * 2;
      const shown = g.items.slice(0, MAX_PER_GROUP);
      const color = COLORS[gi % COLORS.length];
      const nodes = shown.map((label, i) => {
        const t = shown.length === 1 ? 0.5 : (i + 0.5) / shown.length;
        const ang = start + span * 0.08 + span * 0.84 * t;
        const ring = i % 2 === 0 ? 1 : 0.78;
        const rx = 380 * ring, ry = 222 * ring;
        const x = cx + rx * Math.cos(ang), y = cy + ry * Math.sin(ang);
        const bend = 0.18 * (i % 2 === 0 ? 1 : -1);
        const mx = (cx + x) / 2 + (cy - y) * bend, my = (cy + y) / 2 + (x - cx) * bend;
        return { label, x, y, d: `M ${cx} ${cy} Q ${mx} ${my} ${x} ${y}`, n: idx++ };
      });
      start += span;
      return { ...g, color, nodes, hidden: g.items.length - shown.length };
    });
  }, [groups, cx, cy]);

  const total = groups.reduce((a, g) => a + g.items.length, 0);

  return (
    <div className="igraph">
      <svg viewBox={`0 0 ${W} ${H}`}>
        <defs>
          <radialGradient id="coreGlow">
            <stop offset="0" stopColor="#e0a06a" stopOpacity="0.55" />
            <stop offset="1" stopColor="#e0a06a" stopOpacity="0" />
          </radialGradient>
        </defs>
        <ellipse cx={cx} cy={cy} rx="380" ry="222" className="ig-orbit" />
        <ellipse cx={cx} cy={cy} rx="296" ry="173" className="ig-orbit" />
        <circle cx={cx} cy={cy} r="120" fill="url(#coreGlow)" className="ig-glow" />

        {laid.map((g) =>
          g.nodes.map((nd) => (
            <g key={g.key + nd.label}>
              <path d={nd.d} pathLength={1} className="ig-line" style={{ stroke: g.color, animationDelay: `${nd.n * 24}ms` }} />
              <path d={nd.d} pathLength={1} className="ig-flow" style={{ stroke: g.color, animationDelay: `${(nd.n % 9) * 330}ms` }} />
            </g>
          ))
        )}

        {laid.map((g) =>
          g.nodes.map((nd) => (
            <g
              key={"n" + g.key + nd.label}
              className="ig-node"
              style={{ animationDelay: `${300 + nd.n * 24}ms`, transformOrigin: `${nd.x}px ${nd.y}px` }}
              onClick={() => onPick?.(g.key, nd.label)}
              onMouseEnter={() => setHover({ label: nd.label, group: g.label, color: g.color })}
              onMouseLeave={() => setHover(null)}
            >
              <circle cx={nd.x} cy={nd.y} r="12" className="ig-hit" />
              <circle cx={nd.x} cy={nd.y} r="4.2" fill={g.color} />
              <circle cx={nd.x} cy={nd.y} r="8" fill="none" stroke={g.color} strokeOpacity=".35" />
            </g>
          ))
        )}

        <circle cx={cx} cy={cy} r="54" className="ig-core" />
        <circle cx={cx} cy={cy} r="54" className="ig-pulse" />
        <text x={cx} y={cy - 4} textAnchor="middle" className="ig-title">
          {center.length > 16 ? center.slice(0, 15) + "…" : center}
        </text>
        <text x={cx} y={cy + 16} textAnchor="middle" className="ig-sub">
          {sub ?? `${total} dependents`}
        </text>
      </svg>

      <div className="ig-legend">
        {laid.map((g) => (
          <span key={g.key} className="ig-chip">
            <i style={{ background: g.color }} />
            {g.label} <b>{g.items.length}</b>
            {g.hidden > 0 && <em> (showing {MAX_PER_GROUP})</em>}
          </span>
        ))}
        {laid.length === 0 && <span className="muted">Nothing depends on this object (in the data available).</span>}
      </div>
      <div className="ig-caption" style={{ opacity: hover ? 1 : 0 }}>
        {hover && (
          <>
            <i style={{ background: hover.color }} />
            <span>{hover.group}</span>
            <b>{hover.label}</b>
            {onPick && <em>click to open</em>}
          </>
        )}
      </div>
    </div>
  );
}
