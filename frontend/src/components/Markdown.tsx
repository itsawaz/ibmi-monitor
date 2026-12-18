import { Fragment, type ReactNode } from "react";

const JOB = /\b\d{6}\/[A-Za-z0-9#$@_.]{1,10}\/[A-Za-z0-9#$@_.]{1,10}\b/;
const TOKEN = new RegExp("(`[^`]+`|\\*\\*[^*]+\\*\\*|__[^_]+__|\\*[^*\\s][^*]*\\*|" + JOB.source + ")", "g");

/** Inline formatting. Job names become links to the job drawer. Everything is built as React nodes, never as HTML. */
function inline(text: string, onJob?: (job: string) => void): ReactNode[] {
  return text.split(TOKEN).filter((p) => p !== "").map((part, i) => {
    const job = part.match(JOB)?.[0];
    const link = job && onJob && (part === job || part === `\`${job}\``);
    if (link) return <a key={i} className="joblink" onClick={() => onJob!(job!)}>{part.replace(/`/g, "")}</a>;
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) return <code key={i}>{part.slice(1, -1)}</code>;
    if ((part.startsWith("**") && part.endsWith("**")) || (part.startsWith("__") && part.endsWith("__"))) return <strong key={i}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2) return <em key={i}>{part.slice(1, -1)}</em>;
    return <Fragment key={i}>{part}</Fragment>;
  });
}

/** A small Markdown subset: headings, bullet and numbered lists, code blocks, bold, italic, code. */
export default function Markdown({ text, onJob, doc = false }: { text: string; onJob?: (job: string) => void; doc?: boolean }) {
  const lines = text.replace(/\r/g, "").split("\n");
  const out: ReactNode[] = [];
  let i = 0;
  let key = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (line.trim().startsWith("```")) {
      const code: string[] = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith("```")) code.push(lines[i++]);
      i++;
      out.push(<pre key={key++} className="code">{code.join("\n")}</pre>);
      continue;
    }
    const h = line.match(/^(#{1,4})\s+(.*)$/);
    if (h) {
      const Tag = (`h${Math.min(h[1].length + (doc ? 0 : 2), 5)}`) as "h1" | "h2" | "h3" | "h4" | "h5";
      out.push(<Tag key={key++}>{inline(h[2], onJob)}</Tag>);
      i++;
      continue;
    }
    if (line.trim().startsWith("|") && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(lines[i + 1])) {
      const cells = (l: string) => l.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
      const head = cells(line);
      i += 2;
      const body: string[][] = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) body.push(cells(lines[i++]));
      out.push(
        <div key={key++} className="mdtable-wrap">
          <table className="mdtable">
            <thead><tr>{head.map((c, n) => <th key={n}>{inline(c, onJob)}</th>)}</tr></thead>
            <tbody>{body.map((r, n) => <tr key={n}>{r.map((c, m) => <td key={m}>{inline(c, onJob)}</td>)}</tr>)}</tbody>
          </table>
        </div>
      );
      continue;
    }
    const li = line.match(/^(\s*)([-*•]|\d+[.)])\s+(.*)$/);
    if (li) {
      const ordered = /\d/.test(li[2]);
      const items: { depth: number; body: string }[] = [];
      while (i < lines.length) {
        const m = lines[i].match(/^(\s*)([-*•]|\d+[.)])\s+(.*)$/);
        if (!m) break;
        items.push({ depth: Math.floor(m[1].length / 2), body: m[3] });
        i++;
      }
      const List = ordered ? "ol" : "ul";
      out.push(
        <List key={key++}>
          {items.map((it, n) => <li key={n} style={{ marginLeft: it.depth * 16 }}>{inline(it.body, onJob)}</li>)}
        </List>
      );
      continue;
    }
    if (line.trim() === "") {
      i++;
      continue;
    }
    // Always take the current line, or a half-written table row (seen while streaming) would loop forever.
    const para: string[] = [lines[i++]];
    while (i < lines.length && lines[i].trim() !== "" && !/^(#{1,4}\s|```|\||\s*([-*•]|\d+[.)])\s)/.test(lines[i])) para.push(lines[i++]);
    out.push(<p key={key++}>{inline(para.join(" "), onJob)}</p>);
  }
  return <div className={`md ${doc ? "doc" : ""}`}>{out}</div>;
}
