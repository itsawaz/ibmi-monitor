import { Fragment, useMemo, useState, type CSSProperties, type ReactNode } from "react";
import type { Row } from "../api";
import { download, renderCell, StatusChip, isStatusColumn, toCsv } from "../format";
import RecordView from "./RecordView";

const label = (k: string) => k.replace(/_/g, " ");

export default function DataTable({
  rows,
  columns,
  empty = "No rows",
  filterable = true,
  accent,
  onRowClick,
  expandable = false,
  formats,
  exportName,
  maxHeight,
  facets,
  onRowHover,
}: {
  rows: Row[] | undefined;
  columns?: string[];
  empty?: string;
  filterable?: boolean;
  /** Column rendered in copper, like the zone names in the reference design. */
  accent?: string;
  /** Click a row to drill down (opens a detail drawer, for example). */
  onRowClick?: (row: Row) => void;
  /** Click a row to expand every field of it inline. Ignored when onRowClick is set. */
  expandable?: boolean;
  formats?: Record<string, (v: string | number | null, row: Row) => ReactNode>;
  /** Shows a CSV download button. */
  exportName?: string;
  maxHeight?: number;
  /** Columns to offer as click filters: chips for a few values, a dropdown for many. They combine with the search box. */
  facets?: string[];
  /** Called when the pointer rests on a row. Use it to prefetch the detail. */
  onRowHover?: (row: Row) => void;
}) {
  const [sel, setSel] = useState<Record<string, string>>({});
  const [filter, setFilter] = useState("");
  const [sort, setSort] = useState<{ key: string; dir: 1 | -1 } | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const data = rows ?? [];
  const cols = columns ?? (data[0] ? Object.keys(data[0]) : []);

  const facetValues = useMemo(
    () =>
      (facets ?? []).filter((c) => data.some((r) => r[c] !== undefined)).map((c) => {
        const m = new Map<string, number>();
        data.forEach((r) => {
          const v = String(r[c] ?? "");
          if (v) m.set(v, (m.get(v) ?? 0) + 1);
        });
        return { col: c, values: [...m.entries()].sort((a, b) => b[1] - a[1]) };
      }),
    [data, facets]
  );
  const active = Object.values(sel).filter(Boolean).length + (filter ? 1 : 0);

  const shown = useMemo(() => {
    let out = data;
    for (const [c, v] of Object.entries(sel)) if (v) out = out.filter((r) => String(r[c] ?? "") === v);
    if (filter) {
      // every word must match somewhere in the row
      const terms = filter.toLowerCase().split(/\s+/).filter(Boolean);
      out = out.filter((r) => {
        const text = cols.map((c) => String(r[c] ?? "")).join(" ").toLowerCase();
        return terms.every((t) => text.includes(t));
      });
    }
    if (sort) {
      out = [...out].sort((a, b) => {
        const x = a[sort.key] ?? "";
        const y = b[sort.key] ?? "";
        return (typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y))) * sort.dir;
      });
    }
    return out;
  }, [data, cols, filter, sort, sel]);

  if (!data.length) return <p className="muted empty">{empty}</p>;
  const accentCol = accent ?? cols[0];
  const clickable = !!onRowClick || expandable;

  return (
    <div>
      {facetValues.map(({ col, values }) =>
        values.length > 1 && values.length <= 12 ? (
          <div key={col} className="facets">
            <span className="facet-label">{col.replace(/_/g, " ")}</span>
            {values.map(([v, n]) => (
              <button key={v} className={`facet ${sel[col] === v ? "on" : ""}`} onClick={() => setSel({ ...sel, [col]: sel[col] === v ? "" : v })}>
                {isStatusColumn(col) ? <StatusChip value={v} /> : v} <b>{n}</b>
              </button>
            ))}
          </div>
        ) : null
      )}
      {(filterable && data.length > 8) || exportName || active > 0 || facetValues.some((f) => f.values.length > 12) ? (
        <div className="table-tools">
          {filterable && data.length > 8 && (
            <input className="filter" placeholder="Filter rows… (several words narrow it down)" value={filter} onChange={(e) => setFilter(e.target.value)} />
          )}
          {facetValues.filter((f) => f.values.length > 12).map(({ col, values }) => (
            <select key={col} className="facet-select" value={sel[col] ?? ""} onChange={(e) => setSel({ ...sel, [col]: e.target.value })}>
              <option value="">{col.replace(/_/g, " ")}: all ({values.length})</option>
              {values.map(([v, n]) => <option key={v} value={v}>{v} ({n})</option>)}
            </select>
          ))}
          {active > 0 && <button className="ghost" onClick={() => { setFilter(""); setSel({}); }}>Clear filters</button>}
          {exportName && (
            <button className="ghost" onClick={() => download(`${exportName}.csv`, toCsv(shown, cols))}>
              Export CSV
            </button>
          )}
        </div>
      ) : null}
      <div className="table-wrap" style={maxHeight ? { maxHeight } : undefined}>
        <table>
          <thead>
            <tr>
              {cols.map((c) => (
                <th key={c} onClick={() => setSort((s) => (s?.key === c ? { key: c, dir: (-s.dir) as 1 | -1 } : { key: c, dir: 1 }))}>
                  {label(c)} {sort?.key === c ? (sort.dir === 1 ? "▲" : "▼") : ""}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.slice(0, 500).map((r, i) => (
              <Fragment key={i}>
                <tr
                  className={clickable ? "click" : ""}
                  style={{ "--i": Math.min(i, 18) } as CSSProperties}
                  onMouseEnter={onRowHover ? () => onRowHover(r) : undefined}
                  onClick={() => (onRowClick ? onRowClick(r) : expandable ? setOpen(open === i ? null : i) : undefined)}
                >
                  {cols.map((c) => (
                    <td key={c} className={c === accentCol ? "accent" : ""}>
                      {formats?.[c] ? formats[c](r[c], r) : renderCell(c, r[c])}
                    </td>
                  ))}
                </tr>
                {expandable && open === i && (
                  <tr className="expanded">
                    <td colSpan={cols.length}>
                      <RecordView record={r} compact />
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
      <div className="muted small count">
        {shown.length} of {data.length} rows{active > 0 ? " (filtered)" : ""}{shown.length > 500 ? " (first 500 shown)" : ""}
        {clickable ? (onRowClick ? " · click a row for details" : " · click a row to expand") : ""}
      </div>
    </div>
  );
}
