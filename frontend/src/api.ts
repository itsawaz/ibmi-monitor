import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";

export type Row = Record<string, string | number | null>;
type Params = Record<string, string | boolean | undefined>;

/* ------------------------------------------------------------------ request layer */

function buildUrl(path: string, params: Params) {
  const qs = new URLSearchParams();
  for (const k of Object.keys(params).sort()) {
    const v = params[k];
    if (v !== undefined && v !== "" && v !== false) qs.set(k, String(v));
  }
  const s = qs.toString();
  return `/api${path}${s ? "?" + s : ""}`;
}

// A tiny store so the UI can show a thin progress line whenever something is loading.
let pending = 0;
const listeners = new Set<() => void>();
const bump = (d: number) => {
  pending += d;
  listeners.forEach((l) => l());
};
export const useFetching = () => useSyncExternalStore((cb) => (listeners.add(cb), () => listeners.delete(cb)), () => pending > 0);

const cache = new Map<string, { data: unknown; at: number }>();
const inflight = new Map<string, Promise<unknown>>();

let onUnauthorized: (() => void) | null = null;
export const setUnauthorizedHandler = (fn: (() => void) | null) => { onUnauthorized = fn; };

/** Forget everything loaded so far, for example when someone signs out or in as another user. */
export function clearCache() {
  cache.clear();
  inflight.clear();
}

async function failure(res: Response, url: string): Promise<Error> {
  if (res.status === 401 && !url.startsWith("/api/session")) onUnauthorized?.();
  let detail = res.statusText;
  try {
    detail = (await res.json()).detail ?? detail;
  } catch {
    /* ignore */
  }
  return new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
}

export async function post<T>(path: string, body: unknown): Promise<T> {
  const url = `/api${path}`;
  const res = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!res.ok) throw await failure(res, url);
  return res.json();
}

/** POST and read a plain-text stream (the AI answer), calling `onChunk` as text arrives. Returns the response headers. */
export async function streamPost(path: string, body: unknown, onChunk: (text: string) => void, signal?: AbortSignal): Promise<Headers> {
  const url = `/api${path}`;
  const res = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal });
  if (!res.ok || !res.body) throw await failure(res, url);
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    onChunk(dec.decode(value, { stream: true }));
  }
  return res.headers;
}

async function request<T>(url: string): Promise<T> {
  const res = await fetch(url);
  if (!res.ok) {
    throw await failure(res, url);
  }
  return res.json();
}

export async function api<T>(path: string, params: Params = {}): Promise<T> {
  return request<T>(buildUrl(path, params));
}

/* ------------------------------------------------------------------ shared cache (stale while revalidate) */


/** One request per URL at a time, and every caller shares the result and the cache. */
function fetchShared<T>(url: string): Promise<T> {
  const running = inflight.get(url);
  if (running) return running as Promise<T>;
  bump(1);
  const p = request<T>(url)
    .then((data) => {
      cache.set(url, { data, at: Date.now() });
      return data;
    })
    .finally(() => {
      inflight.delete(url);
      bump(-1);
    });
  inflight.set(url, p);
  return p;
}

/** Warm the cache so the screen opens instantly. Errors are ignored: the real request will report them. */
export function prefetch(path: string, params: Params = {}, maxAgeMs = 20000) {
  const url = buildUrl(path, params);
  const hit = cache.get(url);
  if (hit && Date.now() - hit.at < maxAgeMs) return;
  fetchShared(url).catch(() => undefined);
}

export function useDebounced<T>(value: T, ms = 350): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

/**
 * Load data now and optionally every `intervalMs`.
 * Cached data shows immediately and is refreshed in the background. When the parameters change,
 * the previous result stays on screen (`refreshing` is true) instead of flashing a spinner.
 */
export function usePoll<T>(path: string, params: Params, intervalMs = 0) {
  const url = buildUrl(path, params);
  const cached = cache.get(url);
  const [data, setData] = useState<T | null>((cached?.data as T) ?? null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(!cached);
  const [updated, setUpdated] = useState<Date | null>(cached ? new Date(cached.at) : null);
  const last = useRef<{ path: string; data: T | null }>({ path, data: (cached?.data as T) ?? null });
  const urlRef = useRef(url);
  urlRef.current = url;

  const load = useCallback(async () => {
    const mine = url;
    setRefreshing(true);
    try {
      const d = await fetchShared<T>(mine);
      if (urlRef.current !== mine) return; // parameters changed while waiting
      setData(d);
      last.current = { path, data: d };
      setError(null);
      setUpdated(new Date());
    } catch (e) {
      if (urlRef.current === mine) setError((e as Error).message);
    } finally {
      if (urlRef.current === mine) setRefreshing(false);
    }
  }, [url, path]);

  useEffect(() => {
    const hit = cache.get(url);
    if (hit) {
      setData(hit.data as T);
      setUpdated(new Date(hit.at));
    } else if (last.current.path !== path) {
      setData(null); // different endpoint: never show another screen's data
    }
    setError(null);
    if (!hit || Date.now() - hit.at > 2500) load();
    else setRefreshing(false);
    if (!intervalMs) return;
    const t = setInterval(load, intervalMs);
    return () => clearInterval(t);
  }, [url, load, intervalMs, path]);

  // `loading` means "nothing to show yet". Once there is data, refreshes happen quietly.
  return { data, error, loading: data === null && !error, refreshing, updated, reload: load };
}
