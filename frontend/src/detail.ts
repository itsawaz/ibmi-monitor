import { useCallback } from "react";
import { useSearchParams } from "react-router-dom";

/**
 * The open detail drawer lives in the URL (`?d=job|123456/USER/NAME`) so it can be bookmarked and shared,
 * and the browser back button closes it.
 *
 * kinds: job(name) · sbs(name, library) · jobq(name, library) · outq(name, library) · sched(entry)
 *        file(library, name) · prog(library, name) · obj(library, name, type)
 */
export type DetailKind = "job" | "sbs" | "jobq" | "outq" | "sched" | "file" | "prog" | "obj";

export function useDetail() {
  const [params, setParams] = useSearchParams();
  const raw = params.get("d");
  const parts = raw ? raw.split("|") : [];

  const openRaw = useCallback(
    (value: string | null, replace = false) =>
      setParams(
        (p) => {
          const n = new URLSearchParams(p);
          if (value) n.set("d", value);
          else n.delete("d");
          return n;
        },
        { replace }
      ),
    [setParams]
  );

  const open = useCallback((kind: DetailKind, ...args: (string | number | null | undefined)[]) => openRaw([kind, ...args.map((a) => a ?? "")].join("|")), [openRaw]);

  return { raw, kind: (parts[0] as DetailKind | undefined) ?? null, args: parts.slice(1), open, openRaw, close: () => openRaw(null, true) };
}
