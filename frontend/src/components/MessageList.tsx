import { useState } from "react";
import type { Row } from "../api";
import { Severity } from "../format";

/** Job log or history log entries. Click one to see the second-level text and where it came from. */
export default function MessageList({ rows, onJob, empty = "No messages" }: { rows: Row[]; onJob?: (job: string) => void; empty?: string }) {
  const [open, setOpen] = useState<number | null>(null);
  if (!rows.length) return <p className="muted empty">{empty}</p>;
  return (
    <div className="msglist">
      {rows.map((r, i) => {
        const sev = Number(r.severity ?? 0);
        const isOpen = open === i;
        const from = [r.from_library, r.from_program, r.from_module, r.from_procedure].filter(Boolean).join(" · ");
        const to = [r.to_library, r.to_program, r.to_module, r.to_procedure].filter(Boolean).join(" · ");
        return (
          <div key={i} className={`msg sev-${sev >= 60 ? "bad" : sev >= 30 ? "warn" : "ok"} ${isOpen ? "open" : ""}`} style={{ animationDelay: `${Math.min(i, 20) * 18}ms` }}>
            <button className="msg-head" onClick={() => setOpen(isOpen ? null : i)}>
              <time>{String(r.message_timestamp ?? "").replace("T", " ").slice(0, 19)}</time>
              <span className="mid">{r.message_id || "-"}</span>
              <Severity value={sev} />
              <span className="mtype">{String(r.message_type ?? "").toLowerCase()}</span>
              <span className="mtext">{r.message_text}</span>
            </button>
            {isOpen && (
              <div className="msg-body">
                {r.message_second_level_text && <pre>{r.message_second_level_text}</pre>}
                <dl>
                  {r.from_job && (
                    <div>
                      <dt>from job</dt>
                      <dd>{onJob ? <a onClick={() => onJob(String(r.from_job))}>{r.from_job}</a> : r.from_job}</dd>
                    </div>
                  )}
                  {r.from_user && <div><dt>user</dt><dd>{r.from_user}</dd></div>}
                  {from && <div><dt>from program</dt><dd>{from}{r.from_instruction ? ` @ ${r.from_instruction}` : ""}</dd></div>}
                  {to && <div><dt>to program</dt><dd>{to}{r.to_instruction ? ` @ ${r.to_instruction}` : ""}</dd></div>}
                  {r.message_file && <div><dt>message file</dt><dd>{r.message_library}/{r.message_file}</dd></div>}
                  {r.ordinal_position !== undefined && <div><dt>position</dt><dd>{r.ordinal_position}</dd></div>}
                </dl>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
