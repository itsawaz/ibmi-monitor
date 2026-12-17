import { useCallback } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

/**
 * The open detail drawer lives in the URL (`?d=job|123456/USER/NAME`) so it can be bookmarked and shared.
 *
 * Opening an item adds a browser history entry, so the drawer's Back button and the browser's Back button do the
 * same thing: step to the previous item, or back to the list when there is none. Close removes the whole trail.
 *
 * kinds: job(name) · sbs(name, library) · jobq(name, library) · outq(name, library) · sched(entry)
 *        file(library, name) · prog(library, name) · obj(library, name, type)
 */
export type DetailKind = "job" | "sbs" | "jobq" | "outq" | "sched" | "file" | "prog" | "obj";

// React Router keeps the position in the history stack in `history.state.idx`.
const position = () => ((window.history.state as { idx?: number } | null)?.idx ?? 0) as number;

// Where the history stood before the first drawer of this trail was opened. `null` when the page was loaded
// straight onto a drawer (a shared link or a reload), so there is no earlier list entry of ours to return to.
let baseIdx: number | null = null;

export function useDetail() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const raw = params.get("d");
  const parts = raw ? raw.split("|") : [];
  /** How many drawers were opened on top of the list since it was last showing. */
  const depth = raw && baseIdx !== null ? Math.max(0, position() - baseIdx) : 0;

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

  const open = useCallback(
    (kind: DetailKind, ...args: (string | number | null | undefined)[]) => {
      if (!new URLSearchParams(window.location.search).get("d")) baseIdx = position(); // first drawer from the list
      openRaw([kind, ...args.map((a) => a ?? "")].join("|"));
    },
    [openRaw]
  );

  /** Previous item, or the list when this is the first one. */
  const back = useCallback(() => {
    if (depth > 0) navigate(-1);
    else openRaw(null, true);
  }, [depth, navigate, openRaw]);

  /** Close the drawer and return to the list, whatever the trail. */
  const close = useCallback(() => {
    if (depth > 0) navigate(-depth);
    else openRaw(null, true);
  }, [depth, navigate, openRaw]);

  return { raw, kind: (parts[0] as DetailKind | undefined) ?? null, args: parts.slice(1), open, openRaw, back, close, depth };
}
