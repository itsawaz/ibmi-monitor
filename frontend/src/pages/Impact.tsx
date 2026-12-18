import { useEffect, useState } from "react";
import { useAuth } from "../auth";
import { useSearchParams } from "react-router-dom";
import { usePoll, type Row } from "../api";
import DataTable from "../components/DataTable";
import AiPanel from "../components/AiPanel";
import ImpactGraph, { type GraphGroup } from "../components/ImpactGraph";
import { AnimatedNumber } from "../components/viz";
import { Err, Loading, Panel } from "../components/ui";
import { useDetail } from "../detail";

type Mode = "file" | "field" | "object" | "program";

const PROGRAM_COLS = ["program_library", "program", "program_type", "program_text", "referenced_object", "object_type", "file_usage", "access"];
const NO_ACCESS = PROGRAM_COLS.filter((c) => c !== "access");

const uniq = (xs: string[]) => [...new Set(xs)];
const splitLabel = (label: string): [string, string] => {
  const i = label.indexOf("/");
  return [label.slice(0, i), label.slice(i + 1)];
};
const programNames = (rows: Row[]) => uniq(rows.map((r) => `${r.program_library}/${r.program}`));

interface PgmStatus { pgmref_available: boolean; last_refreshed?: string; reference_rows?: number; table: string; reason?: string }
interface PgmSource { library: string; table_name: string; table: string; yours: boolean; selected: boolean }

const SCAN_COMMAND = "DSPPGMREF PGM(YOURLIB/*ALL) OBJTYPE(*ALL) OUTPUT(*OUTFILE) OUTFILE(YOURLIB/PGMREF) OUTMBR(*FIRST *REPLACE)";

/** Where "which programs use this?" comes from, and how to turn it on. Everything else works without it. */
function Status() {
  const { data } = usePoll<PgmStatus>("/impact/status", {}, 0);
  const { setPgmref } = useAuth();
  const [changing, setChanging] = useState(false);
  const [help, setHelp] = useState(false);
  const found = usePoll<{ rows: PgmSource[] }>("/impact/sources", {}, 0);
  const [error, setError] = useState<string | null>(null);
  if (!data) return null;

  const use = async (table: string) => {
    setError(null);
    try { await setPgmref(table); } catch (e) { setError((e as Error).message); }
  };

  if (data.pgmref_available && !changing) {
    return (
      <div className="status-line">
        <span className="live-dot" /> Programs that use an object come from <b>{data.table}</b> · <AnimatedNumber value={data.reference_rows ?? 0} /> references · stamp {data.last_refreshed ?? "n/a"}
        <button className="linklike" onClick={() => setChanging(true)}>change</button>
      </div>
    );
  }

  const rows = found.data?.rows ?? [];
  return (
    <Panel title={data.pgmref_available ? "Choose the program usage data" : "Turn on “which programs use this?”"} className="setup" delay={0}
      hint="Everything on this page already works without it: fields, logical files, views, indexes, triggers, foreign keys and SQL routines. The list of programs needs one extra source.">
      <div className="explain">
        <p>
          IBM i keeps the list of files each program uses inside the program itself. The only way to get that list out is the
          <code>DSPPGMREF</code> command, which writes it to a table. This app is read-only, so it cannot run commands. It reads that table instead.
          Someone runs the command once for the libraries that matter (and nightly if you want it fresh), and then <b>every user can use the same table</b>.
        </p>
      </div>
      <h4 className="mini">Tables of this kind that you can read</h4>
      {found.loading ? <Loading text="Looking for program reference tables" rows={2} /> : rows.length === 0 ? (
        <p className="muted">None found. Ask an administrator to create one (below), or create one in your own library.</p>
      ) : (
        <div className="sources">
          {rows.slice(0, 12).map((r) => (
            <button key={r.table} className={`source ${r.selected ? "on" : ""}`} onClick={() => use(r.table)}>
              <b>{r.table}</b>
              <small>{r.yours ? "yours" : r.selected ? "in use" : "readable"}</small>
            </button>
          ))}
          {rows.length > 12 && <span className="muted small">and {rows.length - 12} more. Type a name below to use any of them.</span>}
        </div>
      )}
      <form className="row tight" onSubmit={(e) => { e.preventDefault(); const t = String(new FormData(e.currentTarget).get("table") ?? "").trim(); if (t) use(t); }}>
        <input name="table" placeholder="or type LIBRARY.TABLE" />
        <button>Use it</button>
        {data.pgmref_available && <button type="button" className="ghost" onClick={() => setChanging(false)}>Cancel</button>}
      </form>
      {error && <div className="error">{error}</div>}
      <button className="linklike" onClick={() => setHelp(!help)}>{help ? "Hide" : "Show"} how to create one</button>
      {help && (
        <div className="fade-in">
          <p className="muted small">Run this once on the IBM i (5250 or SSH), replacing YOURLIB, then pick the table above. Add one line per library, using <code>*ADD</code> instead of <code>*REPLACE</code> after the first.</p>
          <pre className="code">{SCAN_COMMAND}</pre>
        </div>
      )}
    </Panel>
  );
}

const openProgram = (open: ReturnType<typeof useDetail>["open"]) => (r: Row) => open("prog", String(r.program_library), String(r.program));

function Warnings({ list }: { list: string[] }) {
  // Program usage being unavailable is expected until a program reference table is chosen, so it is a note, not an error.
  return <>{list.map((w, i) => <div key={i} className={w.startsWith("Program usage") ? "note" : "error small"}>{w}</div>)}</>;
}

interface FileDetail {
  file: Row; columns: Row[]; views: Row[]; indexes: Row[]; triggers: Row[];
  foreign_keys: Row[]; routines: Row[]; programs: Row[]; warnings: string[];
}

export function FileDetailView({ library, name }: { library: string; name: string }) {
  const { data, error, loading } = usePoll<FileDetail>("/impact/files/detail", { library, name }, 0);
  const { open } = useDetail();
  const pick = (key: string, label: string) => {
    const [lib, nm] = splitLabel(label);
    if (key === "pgm") open("prog", lib, nm);
    else if (key === "view" || key === "idx" || key === "fk") open("file", lib, nm);
  };
  if (loading) return <Loading text="Tracing dependencies" />;
  if (error) return <Err msg={error} />;
  if (!data) return null;

  const groups: GraphGroup[] = [
    { key: "pgm", label: "Programs", items: programNames(data.programs) },
    { key: "view", label: "Logicals / views", items: data.views.map((v) => `${v.dependent_schema}/${v.system_dependent_name || v.dependent_name}`) },
    { key: "idx", label: "Indexes", items: data.indexes.map((v) => `${v.index_schema}/${v.system_index_name || v.index_name}`) },
    { key: "trg", label: "Triggers", items: data.triggers.map((v) => `${v.trigger_schema}/${v.trigger_name}`) },
    { key: "fk", label: "FK children", items: data.foreign_keys.map((v) => `${v.child_schema}/${v.child_table}`) },
    { key: "rtn", label: "Routines", items: uniq(data.routines.map((v) => `${v.routine_schema}/${v.routine_name}`)) },
  ];

  return (
    <>
      <AiPanel scope={{ type: "file", library: String(data.file.system_table_schema), name: String(data.file.system_table_name) }} title="AI impact assessment" hint="Gemini weighs what depends on this file and what to test before changing it." askLabel="Ask, for example: what breaks if I widen a field?" />
      <Panel title={`Impact map · ${data.file.system_table_schema}/${data.file.system_table_name}`} delay={0} hint={String(data.file.table_text ?? "")}>
        <ImpactGraph center={String(data.file.system_table_name)} sub={String(data.file.system_table_schema)} groups={groups} onPick={pick} />
        <Warnings list={data.warnings} />
      </Panel>
      <Panel title="Programs using this file (directly or through a logical/view/index)" delay={1}>
        <DataTable rows={data.programs} columns={PROGRAM_COLS} accent="program" onRowClick={openProgram(open)} exportName="programs-using-file" />
      </Panel>
      <div className="two">
        <Panel title="Logicals and views built over it" delay={2}><DataTable rows={data.views} onRowClick={(r) => open("file", String(r.dependent_schema), String(r.system_dependent_name || r.dependent_name))} /></Panel>
        <Panel title="Indexes" delay={2}><DataTable rows={data.indexes} onRowClick={(r) => open("file", String(r.index_schema), String(r.system_index_name || r.index_name))} /></Panel>
        <Panel title="Triggers" delay={3}><DataTable rows={data.triggers} expandable /></Panel>
        <Panel title="Foreign keys referencing this file" delay={3}><DataTable rows={data.foreign_keys} onRowClick={(r) => open("file", String(r.child_schema), String(r.child_table))} /></Panel>
      </div>
      <Panel title="SQL routines depending on it" delay={4}><DataTable rows={data.routines} expandable /></Panel>
      <Panel title="Fields" delay={5}><DataTable rows={data.columns} accent="column_name" expandable exportName="fields" /></Panel>
    </>
  );
}

function FileMode({ q }: { q: { name: string; library: string } }) {
  const [picked, setPicked] = useState<{ library: string; name: string } | null>(null);
  const { data, error, loading } = usePoll<{ rows: Row[] }>("/impact/files", q, 0);
  useEffect(() => {
    if (data?.rows.length === 1) setPicked({ library: String(data.rows[0].system_table_schema), name: String(data.rows[0].system_table_name) });
  }, [data]);
  if (loading) return <Loading text="Searching" />;
  return (
    <>
      <Err msg={error} />
      <Panel title="Matching files · click a row to analyse">
        {data?.rows.length ? (
          <div className="table-wrap">
            <table>
              <thead><tr><th>library</th><th>file</th><th>sql name</th><th>type</th><th>text</th></tr></thead>
              <tbody>
                {data.rows.map((r, i) => (
                  <tr key={i} className="click" style={{ ["--i" as string]: Math.min(i, 18) }} onClick={() => setPicked({ library: String(r.system_table_schema), name: String(r.system_table_name) })}>
                    <td className="accent">{r.system_table_schema}</td><td>{r.system_table_name}</td><td>{r.table_name}</td><td>{r.table_type}</td><td>{r.table_text}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="muted empty">No files found</p>}
      </Panel>
      {picked && <FileDetailView key={picked.library + picked.name} {...picked} />}
    </>
  );
}

function FieldMode({ q }: { q: { name: string; library: string } }) {
  const [withPrograms, setWith] = useState(true);
  const { open } = useDetail();
  const { data, error, loading } = usePoll<{ fields: Row[]; programs: Row[]; warnings: string[]; note: string }>("/impact/fields", { ...q, include_programs: withPrograms }, 0);
  return (
    <>
      <label className="check"><input type="checkbox" checked={withPrograms} onChange={(e) => setWith(e.target.checked)} /> Include programs using those files</label>
      <Err msg={error} />
      {loading ? <Loading text="Searching" /> : data && (
        <>
          <AiPanel scope={{ type: "field", name: q.name, library: q.library }} title="AI impact assessment" askLabel="Ask, for example: is it safe to change the length of this field?" />
          <Panel title="Impact map" delay={0} hint={data.note}>
            <ImpactGraph
              center={q.name.toUpperCase()}
              sub="field"
              groups={[
                { key: "files", label: "Files", items: uniq(data.fields.filter((f) => f.table_type !== "L" && f.table_type !== "V").map((f) => `${f.system_table_schema}/${f.system_table_name}`)) },
                { key: "views", label: "Logicals / views", items: uniq(data.fields.filter((f) => f.table_type === "L" || f.table_type === "V").map((f) => `${f.system_table_schema}/${f.system_table_name}`)) },
                { key: "pgm", label: "Programs", items: programNames(data.programs) },
              ]}
              onPick={(key, label) => {
                const [lib, nm] = splitLabel(label);
                if (key === "pgm") open("prog", lib, nm);
                else open("file", lib, nm);
              }}
            />
          </Panel>
          <Panel title="Files containing the field" delay={1}><DataTable rows={data.fields} accent="column_name" exportName="field-where-used" onRowClick={(r) => open("file", String(r.system_table_schema), String(r.system_table_name))} /></Panel>
          {withPrograms && (
            <Panel title="Programs using those files" delay={2}>
              <DataTable rows={data.programs} columns={NO_ACCESS} accent="program" onRowClick={openProgram(open)} exportName="programs-using-field" />
            </Panel>
          )}
          <Warnings list={data.warnings} />
        </>
      )}
    </>
  );
}

export function ObjectMode({ q, type }: { q: { name: string; library: string }; type: string }) {
  const { data, error, loading } = usePoll<{ programs: Row[]; bound_by: Row[]; warnings: string[] }>("/impact/objects/where-used", { ...q, type }, 0);
  const { open } = useDetail();
  if (loading) return <Loading text="Searching" />;
  return (
    <>
      <Err msg={error} />
      {data && (
        <>
          <AiPanel scope={{ type: "object", name: q.name, library: q.library, object_type: type }} title="AI impact assessment" askLabel="Ask about changing or retiring this object" />
          <Panel title="Impact map" delay={0}>
            <ImpactGraph
              center={q.name.toUpperCase()}
              sub={type || "object"}
              groups={[
                { key: "pgm", label: "Programs referencing it", items: programNames(data.programs) },
                { key: "bound", label: "Bound programs", items: uniq(data.bound_by.map((b) => `${b.program_library}/${b.program_name}`)) },
              ]}
              onPick={(_k, label) => { const [lib, nm] = splitLabel(label); open("prog", lib, nm); }}
            />
          </Panel>
          <Panel title="Programs referencing the object" delay={1}><DataTable rows={data.programs} columns={NO_ACCESS} accent="program" onRowClick={openProgram(open)} exportName="object-where-used" /></Panel>
          <Panel title="Programs bound to this service program" delay={2}><DataTable rows={data.bound_by} empty="None found (or not a service program)" onRowClick={(r) => open("prog", String(r.program_library), String(r.program_name))} /></Panel>
          <Warnings list={data.warnings} />
        </>
      )}
    </>
  );
}

export function ProgramMode({ q }: { q: { name: string; library: string } }) {
  const { data, error, loading } = usePoll<{ rows: Row[]; warnings?: string[] }>("/impact/programs/references", q, 0);
  const { open } = useDetail();
  if (loading) return <Loading text="Searching" />;
  const rows = data?.rows ?? [];
  const openObject = (type: string, lib: string, nm: string) => (type === "*FILE" ? open("file", lib, nm) : open("obj", lib, nm, type));
  const byType = (t: string) => uniq(rows.filter((r) => r.object_type === t).map((r) => `${r.referenced_library}/${r.referenced_object}`));
  const types = uniq(rows.map((r) => String(r.object_type)));
  return (
    <>
      <Err msg={error} />
      <AiPanel scope={{ type: "program", name: q.name, library: q.library }} title="AI review of this program" askLabel="Ask about this program's dependencies" />
      <Panel title="Dependency map" delay={0}>
        <ImpactGraph center={q.name.toUpperCase()} sub="program" groups={types.map((t) => ({ key: t, label: t, items: byType(t) }))}
          onPick={(t, label) => { const [lib, nm] = splitLabel(label); openObject(t, lib, nm); }} />
      </Panel>
      <Warnings list={data?.warnings ?? []} />
      <Panel title="Objects used by the program" delay={1}><DataTable rows={rows} columns={NO_ACCESS} accent="referenced_object" exportName="program-references" onRowClick={(r) => openObject(String(r.object_type), String(r.referenced_library), String(r.referenced_object))} /></Panel>
    </>
  );
}

const HELP: Record<Mode, string> = {
  file: "Programs, logicals, views, indexes, triggers, foreign keys and fields of a file",
  field: "Every file that contains the field, and the programs using them",
  object: "Programs referencing any object (*PGM, *SRVPGM, *DTAARA, *FILE ...)",
  program: "Everything a program uses",
};

export default function Impact() {
  const [params, setParams] = useSearchParams();
  const urlMode = params.get("mode") as Mode | null;
  const start = { mode: (["file", "field", "object", "program"].includes(urlMode ?? "") ? urlMode : "file") as Mode, name: params.get("name") ?? "", library: params.get("library") ?? "", type: params.get("type") ?? "" };
  const [mode, setMode] = useState<Mode>(start.mode);
  const [name, setName] = useState(start.name);
  const [library, setLibrary] = useState(start.library);
  const [type, setType] = useState(start.type);
  const [submitted, setSubmitted] = useState<{ mode: Mode; name: string; library: string; type: string } | null>(start.name ? start : null);

  return (
    <>
      <Status />
      <div className="tabs">
        {(["file", "field", "object", "program"] as Mode[]).map((m) => (
          <button key={m} className={m === mode ? "active" : ""} onClick={() => { setMode(m); setSubmitted(null); }}>
            {m[0].toUpperCase() + m.slice(1)} where used
          </button>
        ))}
      </div>
      <Panel title="Analyse" className="search" hint={`${HELP[mode]}. Use * as a wildcard.`}>
        <form
          className="row"
          onSubmit={(e) => {
            e.preventDefault();
            if (!name.trim()) return;
            const next = { mode, name: name.trim(), library: library.trim(), type: type.trim() };
            setSubmitted(next);
            setParams(Object.fromEntries(Object.entries(next).filter(([, v]) => v)), { replace: true }); // shareable link
          }}
        >
          <input autoFocus placeholder={mode === "field" ? "Field name" : mode === "program" ? "Program name" : "Name"} value={name} onChange={(e) => setName(e.target.value)} />
          <input placeholder="Library (optional)" value={library} onChange={(e) => setLibrary(e.target.value)} />
          {mode === "object" && (
            <select value={type} onChange={(e) => setType(e.target.value)}>
              <option value="">Any type</option>
              {["*FILE", "*PGM", "*SRVPGM", "*DTAARA", "*DTAQ", "*MSGF"].map((t) => <option key={t}>{t}</option>)}
            </select>
          )}
          <button>Analyse</button>
        </form>
      </Panel>
      {submitted && (
        <div key={JSON.stringify(submitted)} className="fade-in">
          {submitted.mode === "file" && <FileMode q={submitted} />}
          {submitted.mode === "field" && <FieldMode q={submitted} />}
          {submitted.mode === "object" && <ObjectMode q={submitted} type={submitted.type} />}
          {submitted.mode === "program" && <ProgramMode q={submitted} />}
        </div>
      )}
    </>
  );
}
