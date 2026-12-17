import { useMemo, useState } from "react";
import type { Row } from "../api";
import { isIdColumn, isStatusColumn, StatusChip, fmtNum } from "../format";

export interface FieldGroup {
  title: string;
  /** Exact keys, or key prefixes ending in `*`. */
  keys: string[];
}

const pretty = (k: string) => k.replace(/_/g, " ");

function fmt(key: string, v: unknown) {
  if (typeof v === "number" && !isIdColumn(key) && Math.abs(v) >= 1000) return fmtNum(v);
  return String(v);
}

/** Every field of one record, grouped, with search. Empty fields are hidden unless asked for. */
export default function RecordView({ record, groups, compact = false }: { record: Row; groups?: FieldGroup[]; compact?: boolean }) {
  const [q, setQ] = useState("");
  const [showEmpty, setShowEmpty] = useState(false);

  const sections = useMemo(() => {
    const keys = Object.keys(record).filter((k) => showEmpty || (record[k] !== null && record[k] !== ""));
    const used = new Set<string>();
    const match = (pat: string, k: string) => (pat.endsWith("*") ? k.startsWith(pat.slice(0, -1)) : k === pat);
    const out: { title: string; items: string[] }[] = [];
    for (const g of groups ?? []) {
      const items = keys.filter((k) => !used.has(k) && g.keys.some((p) => match(p, k)));
      items.forEach((k) => used.add(k));
      if (items.length) out.push({ title: g.title, items });
    }
    const rest = keys.filter((k) => !used.has(k));
    if (rest.length) out.push({ title: groups ? "Other attributes" : "", items: rest });
    const f = q.toLowerCase();
    return f
      ? out.map((s) => ({ ...s, items: s.items.filter((k) => k.includes(f) || String(record[k] ?? "").toLowerCase().includes(f)) })).filter((s) => s.items.length)
      : out;
  }, [record, groups, q, showEmpty]);

  return (
    <div className={`record ${compact ? "compact" : ""}`}>
      {!compact && (
        <div className="record-tools">
          <input placeholder="Search fields…" value={q} onChange={(e) => setQ(e.target.value)} />
          <label className="check">
            <input type="checkbox" checked={showEmpty} onChange={(e) => setShowEmpty(e.target.checked)} /> show empty
          </label>
        </div>
      )}
      {sections.map((s) => (
        <div key={s.title} className="record-group">
          {s.title && <h4>{s.title}</h4>}
          <dl>
            {s.items.map((k) => (
              <div key={k} title={String(record[k] ?? "")}>
                <dt>{pretty(k)}</dt>
                <dd>{record[k] === null || record[k] === "" ? <em>empty</em> : isStatusColumn(k) ? <StatusChip value={record[k]} /> : fmt(k, record[k])}</dd>
              </div>
            ))}
          </dl>
        </div>
      ))}
      {sections.length === 0 && <p className="muted">No matching fields</p>}
    </div>
  );
}
