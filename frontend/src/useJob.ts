import { useCallback, useEffect, useRef, useState } from "react";

import { cancelJob, fetchJob, isNotFound, type Job } from "./api";

const FIRST_WAIT = 150;
const LONGEST_WAIT = 1000;

const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export const isActive = (job: Job | null) => job?.state === "queued" || job?.state === "running";

/** Starts background work on the server and follows it until it ends or the page closes. */
export function useJob() {
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  // Each start, and closing the page, makes earlier loops stop.
  const current = useRef(0);

  useEffect(
    () => () => {
      current.current += 1;
    },
    [],
  );

  const start = useCallback(async (begin: () => Promise<Job>, onDone?: (job: Job) => void) => {
    const turn = ++current.current;
    const stale = () => current.current !== turn;
    setError(null);
    setStarting(true);
    try {
      let latest = await begin();
      if (stale()) return;
      setJob(latest);
      setStarting(false);
      for (let wait = FIRST_WAIT; isActive(latest); wait = Math.min(wait * 1.3, LONGEST_WAIT)) {
        await pause(wait);
        if (stale()) return;
        latest = await fetchJob(latest.id);
        if (stale()) return;
        setJob(latest);
      }
      if (latest.state === "done") onDone?.(latest);
    } catch (problem) {
      if (stale()) return;
      setStarting(false);
      setJob(null);
      setError(
        isNotFound(problem)
          ? "The server restarted, so this run was lost. Start it again."
          : problem instanceof TypeError
            ? "Can't reach the backend. Check that it is running."
            : (problem as Error).message,
      );
    }
  }, []);

  const cancel = useCallback(() => {
    // Polling picks up the result. If this fails, the run simply carries on.
    if (job) cancelJob(job.id).catch(() => undefined);
  }, [job]);

  return { job, error, busy: starting || isActive(job), start, cancel };
}
