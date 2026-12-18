import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, clearCache, post, setUnauthorizedHandler } from "./api";

export interface SessionInfo {
  authenticated: boolean;
  mode?: "live" | "demo";
  user?: string;
  host?: string;
  pgmref_table?: string;
  ai_enabled?: boolean;
  ai_source?: "own" | "server" | null;
  allowed_hosts: string[];
  demo_allowed: boolean;
}

interface Auth {
  session: SessionInfo | null; // null while we find out
  login: (b: { host: string; user: string; password: string; gemini_key: string; pgmref_table: string }) => Promise<void>;
  demo: () => Promise<void>;
  logout: () => Promise<void>;
  setGeminiKey: (key: string) => Promise<void>;
  setPgmref: (table: string) => Promise<void>;
}

const Ctx = createContext<Auth | null>(null);
export const useAuth = () => {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuth outside AuthProvider");
  return v;
};

const SIGNED_OUT: SessionInfo = { authenticated: false, allowed_hosts: ["pub400.com"], demo_allowed: true };

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<SessionInfo | null>(null);

  useEffect(() => {
    api<SessionInfo>("/session").then(setSession).catch(() => setSession(SIGNED_OUT));
    // any 401 from the API (cookie expired, server restarted) sends the user back to the sign-in screen
    setUnauthorizedHandler(() => {
      clearCache();
      api<SessionInfo>("/session").then(setSession).catch(() => setSession(SIGNED_OUT));
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  const adopt = useCallback((s: SessionInfo) => {
    clearCache(); // never show one user's cached data to another
    setSession(s);
  }, []);

  const value: Auth = {
    session,
    login: async (b) => adopt(await post<SessionInfo>("/session/login", b)),
    demo: async () => adopt(await post<SessionInfo>("/session/demo", {})),
    logout: async () => adopt(await post<SessionInfo>("/session/logout", {})),
    setGeminiKey: async (gemini_key) => setSession(await post<SessionInfo>("/session/gemini", { gemini_key })),
    setPgmref: async (table) => adopt(await post<SessionInfo>("/session/pgmref", { table })),
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
