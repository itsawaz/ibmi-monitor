import { useEffect, useRef, useState } from "react";
import { streamPost } from "../api";
import { useAuth } from "../auth";
import { useDetail } from "../detail";
import Markdown from "./Markdown";
import { Panel } from "./ui";

const KEY_URL = "https://aistudio.google.com/apikey";

/** Writes the full health report with Gemini from every analysis area. Streams, then offers download and print. */
export default function ReportPanel({ library }: { library: string }) {
  const { session, setGeminiKey } = useAuth();
  const { open } = useDetail();
  const [text, setText] = useState("");
  const [state, setState] = useState<"idle" | "gathering" | "writing" | "done">("idle");
  const [error, setError] = useState<string | null>(null);
  const [model, setModel] = useState<string | null>(null);
  const [stamp, setStamp] = useState<string>("");
  const [key, setKey] = useState("");
  const [secs, setSecs] = useState(0);
  const abort = useRef<AbortController | null>(null);
  const enabled = !!session?.ai_enabled;

  useEffect(() => () => abort.current?.abort(), []);
  useEffect(() => {
    if (state !== "gathering") return;
    setSecs(0);
    const t = setInterval(() => setSecs((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, [state]);

  const run = async () => {
    abort.current?.abort();
    const ctl = new AbortController();
    abort.current = ctl;
    setText("");
    setError(null);
    setModel(null);
    setState("gathering");
    try {
      const h = await streamPost("/ai/analyze", { scope: { type: "report", library }, question: "" }, (c) => {
        setState("writing");
        setText((t) => t + c);
      }, ctl.signal);
      setModel(h.get("x-ai-model"));
      setStamp(new Date().toLocaleString());
      setState("done");
    } catch (e) {
      if ((e as Error).name === "AbortError") return;
      setError((e as Error).message);
      setState("idle");
    }
  };

  const download = () => {
    const url = URL.createObjectURL(new Blob([text], { type: "text/markdown" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `ibmi-health-report-${new Date().toISOString().slice(0, 10)}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const busy = state === "gathering" || state === "writing";
  return (
    <Panel title="AI health report" className="ai report-panel" delay={0}
      hint="Gemini reads every area below (workload, storage, database, security, network, reliability, messages) and writes one report with an executive summary, a scorecard, ranked actions and the gaps it could not assess."
      right={model ? <span className="ai-model">{model}</span> : <span className="ai-badge">Gemini</span>}>
      {!enabled ? (
        <div className="ai-setup">
          <p className="muted">The report needs a free Gemini API key.</p>
          <form className="row tight" onSubmit={async (e) => { e.preventDefault(); try { await setGeminiKey(key.trim()); setKey(""); } catch (err) { setError((err as Error).message); } }}>
            <input type="password" autoComplete="off" placeholder="Paste your Gemini API key" value={key} onChange={(e) => setKey(e.target.value)} />
            <button disabled={key.trim().length < 20}>Turn on</button>
            <a className="muted small" href={KEY_URL} target="_blank" rel="noreferrer">Get a free key</a>
          </form>
        </div>
      ) : (
        <div className="row tight">
          <button className="ai-run" onClick={run} disabled={busy}>{busy ? "Writing the report…" : text ? "Write it again" : "Generate the report"}</button>
          {busy && <button className="ghost" onClick={() => { abort.current?.abort(); setState(text ? "done" : "idle"); }}>Stop</button>}
          {text && !busy && (
            <>
              <button className="ghost" onClick={download}>Download (.md)</button>
              <button className="ghost" onClick={() => window.print()}>Print or save as PDF</button>
              <button className="ghost" onClick={() => navigator.clipboard?.writeText(text)}>Copy</button>
            </>
          )}
        </div>
      )}
      {error && <div className="error">{error}</div>}
      {state === "gathering" && (
        <div className="ai-wait"><i /><i /><i /><span>Analysing all eight areas on the system, then writing. This takes up to a minute the first time ({secs}s)</span></div>
      )}
      {text && (
        <article className={`report-doc ${state === "writing" ? "live" : ""}`}>
          <Markdown text={text} onJob={(j) => open("job", j)} doc />
          {state === "done" && <footer>Generated {stamp} by {model} from live data. Review it before acting. This tool never changes anything on the IBM i.</footer>}
        </article>
      )}
      <p className="fine">Sends a capped summary of the analysis (names, counts and messages, never passwords) to Google Gemini. On the free tier Google may use prompts to improve its products, so avoid it for confidential data.</p>
    </Panel>
  );
}
