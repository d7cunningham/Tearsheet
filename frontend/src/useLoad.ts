import { useEffect, useState } from "react";

export type LoadState<T> =
  | { kind: "loading" }
  | { kind: "failed"; error: unknown }
  | { kind: "ready"; data: T };

/** Loads data on mount. `load` must be stable, or it runs again whenever it changes. */
export function useLoad<T>(load: (signal: AbortSignal) => Promise<T>): LoadState<T> {
  const [state, setState] = useState<LoadState<T>>({ kind: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    setState({ kind: "loading" });
    load(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setState({ kind: "ready", data });
      },
      (error: unknown) => {
        if (!controller.signal.aborted) setState({ kind: "failed", error });
      },
    );
    return () => controller.abort();
  }, [load]);

  return state;
}
