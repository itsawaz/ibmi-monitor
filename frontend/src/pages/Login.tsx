import { useState, type FormEvent } from "react";
import { useAuth } from "../auth";

const KEY_URL = "https://aistudio.google.com/apikey";

/** First screen. Each person signs in with their own IBM i profile. Nothing is shared between users. */
export default function Login() {
  const { session, login, demo } = useAuth();
  const hosts = session?.allowed_hosts ?? ["pub400.com"];
  const [host, setHost] = useState(hosts[0]);
  const [user, setUser] = useState("");
  const [password, setPassword] = useState("");
  const [key, setKey] = useState("");
  const [table, setTable] = useState("");
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState<"live" | "demo" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy("live");
    try {
      await login({ host, user: user.trim(), password, gemini_key: key.trim(), pgmref_table: table.trim() });
    } catch (err) {
      setError((err as Error).message);
      setBusy(null);
    }
  };
  const tryDemo = async () => {
    setError(null);
    setBusy("demo");
    try {
      await demo();
    } catch (err) {
      setError((err as Error).message);
      setBusy(null);
    }
  };

  return (
    <div className="login-wrap">
      <form className="login panel" onSubmit={submit} autoComplete="on">
        <h1>IBM i Monitor</h1>
        <p className="login-sub">Sign in with your own IBM i profile. The app only reads, and keeps your password only in an encrypted session cookie until you sign out.</p>

        <label>
          <span>System</span>
          {hosts.length > 1 ? (
            <select value={host} onChange={(e) => setHost(e.target.value)}>{hosts.map((h) => <option key={h}>{h}</option>)}</select>
          ) : (
            <input value={host} readOnly />
          )}
        </label>
        <label>
          <span>User name</span>
          <input autoFocus name="username" autoComplete="username" value={user} onChange={(e) => setUser(e.target.value)} placeholder="Your PUB400 user" maxLength={10} required />
        </label>
        <label>
          <span>Password</span>
          <input type="password" name="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        </label>

        <label>
          <span>Gemini API key <em>optional</em></span>
          <input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder="AIza…  (turns on AI analysis)" />
          <small>
            Free from <a href={KEY_URL} target="_blank" rel="noreferrer">Google AI Studio</a>. Skip it and everything else still works.
            The key stays in your encrypted session and is used only to explain the data on your screen.
          </small>
        </label>

        <button type="button" className="linklike" onClick={() => setMore(!more)}>{more ? "Hide" : "Show"} advanced</button>
        {more && (
          <label className="fade-in">
            <span>Program reference table <em>optional</em></span>
            <input value={table} onChange={(e) => setTable(e.target.value)} placeholder={user ? `${user.toUpperCase()}1.PGMREF` : "LIBRARY.PGMREF"} />
            <small>The DSPPGMREF output file used for "where used". Leave empty to use your user name followed by 1.</small>
          </label>
        )}

        {error && <div className="error">{error}</div>}
        <button className="primary" disabled={busy !== null}>{busy === "live" ? "Connecting…" : "Connect"}</button>
        {session?.demo_allowed && (
          <button type="button" className="ghost wide" disabled={busy !== null} onClick={tryDemo}>
            {busy === "demo" ? "Loading…" : "Explore with sample data"}
          </button>
        )}
        <p className="fine">Your user name and password go to this server only to sign in to the IBM i. They are kept in an encrypted, http-only cookie for this browser session. Sign out to remove them.</p>
      </form>
    </div>
  );
}
