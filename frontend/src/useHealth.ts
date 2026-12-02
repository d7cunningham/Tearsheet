import { useEffect, useState } from "react";

import { fetchHealth, type Health } from "./api";

export type HealthState =
  | { kind: "loading" }
  | { kind: "offline" }
  | { kind: "online"; health: Health };

const POLL_MS = 15_000;

/** Polls the backend so the shell notices when it starts or stops. */
export function useHealth(): HealthState {
  const [state, setState] = useState<HealthState>({ kind: "loading" });

  useEffect(() => {
    const controller = new AbortController();

    async function check() {
      try {
        const health = await fetchHealth(controller.signal);
        if (!controller.signal.aborted) setState({ kind: "online", health });
      } catch {
        if (!controller.signal.aborted) setState({ kind: "offline" });
      }
    }

    void check();
    const timer = setInterval(() => void check(), POLL_MS);
    return () => {
      controller.abort();
      clearInterval(timer);
    };
  }, []);

  return state;
}
