import { useEffect, useRef, useState } from "react";
import { streamPost } from "../api";
import { useAuth } from "../auth";
import { useDetail } from "../detail";
import Markdown from "./Markdown";
import { Panel } from "./ui";

export interface AiScope {
  type: "system" | "job" | "file" | "field" | "object" | "program" | "module";
  job?: string;
  name?: string;
  library?: string;
  object_type?: string;
}

const KEY_URL = "https://aistudio.google.com/apikey";

/** Gemini analysis of the data behind a screen. Starts only when asked, streams the answer as it is written. */
export default function AiPanel({ scope, title = "AI analysis", hint, askLabel = "Ask a question about this data" }: { scope: AiScope; title?: string; hint?: string; askLabel?: string }) {
  const { session, setGeminiKey } = useAuth();
  const { open } = useDetail();
  const [text, setText] = useState("");
  const [state, setState] = useState<"idle" | "gathering" | "writing" | "done">("idle");
  const [error, setError] = useState<string | null>(null);
  const [model, setModel] = useState<string | null>(null);
  const [question, setQuestion] = useState("");
  const [key, setKey] = useState("");
  const abort = useRef<AbortController | null>(null);
  const enabled = !!session?.ai_enabled;

  useEffect(() => () => abort.current?.abort(), []);

  const run = async (q = "") => {
    abort.current?.abort();
    const ctl = new AbortController();
    abort.current = ctl;
    setText("");
    setError(null);
    setModel(null);
    setState("gathering");
    try {
      const headers = await streamPost("/ai/analyze", { scope, question: q }, (chunk) => {
        setState("writing");
        setText((t) => t + chunk);
      }, ctl.signal);
      setModel(headers.get("x-ai-model"));
      setState("done");
    } catch (e) {
      if ((e as Error).name === "AbortError") return;
      setError((e as Error).message);
      setState("idle");
    }
  };

  const busy = state === "gathering" || state === "writing";

  return (
    <Panel title={title} hint={hint} className="ai" right={model ? <span className="ai-model">{model}</span> : <span className="ai-badge">Gemini</span>}>
      {!enabled ? (
        <div className="ai-setup">
          <p className="muted">AI analysis is optional and needs a free Gemini API key.</p>
          <form className="row tight" onSubmit={async (e) => { e.preventDefault(); setError(null); try { await setGeminiKey(key.trim()); setKey(""); } catch (err) { setError((err as Error).message); } }}>
            <input type="password" autoComplete="off" placeholder="Paste your Gemini API key" value={key} onChange={(e) => setKey(e.target.value)} />
            <button disabled={key.trim().length < 20}>Turn on</button>
            <a className="muted small" href={KEY_URL} target="_blank" rel="noreferrer">Get a free key</a>
          </form>
        </div>
      ) : (
        <>
          <div className="row tight">
            <button className="ai-run" onClick={() => run()} disabled={busy}>{busy ? "Analysing…" : text ? "Analyse again" : "Analyse with Gemini"}</button>
            {busy && <button className="ghost" onClick={() => { abort.current?.abort(); setState(text ? "done" : "idle"); }}>Stop</button>}
            {text && !busy && <button className="ghost" onClick={() => navigator.clipboard?.writeText(text)}>Copy</button>}
          </div>
          <form className="row tight ask" onSubmit={(e) => { e.preventDefault(); if (question.trim()) run(question.trim()); }}>
            <input placeholder={askLabel} value={question} onChange={(e) => setQuestion(e.target.value)} maxLength={600} />
            <button className="ghost" disabled={busy || !question.trim()}>Ask</button>
          </form>
        </>
      )}
      {error && <div className="error">{error}</div>}
      {state === "gathering" && <div className="ai-wait"><i /><i /><i /><span>Collecting the data and asking Gemini…</span></div>}
      {text && <div className={`ai-answer ${state === "writing" ? "live" : ""}`}><Markdown text={text} onJob={(j) => open("job", j)} /></div>}
      <p className="fine">
        Sends a capped summary of this data to Google Gemini. On the free tier Google may use prompts to improve its products,
        so avoid it for confidential production data. The answer is a suggestion based on that summary. This tool never changes anything on the IBM i.
      </p>
    </Panel>
  );
}
