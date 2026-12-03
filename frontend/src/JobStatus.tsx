import type { useJob } from "./useJob";

/** Shows how background work is going, with what went wrong if it failed. */
export function JobStatus({ run }: { run: ReturnType<typeof useJob> }) {
  const { job, error, busy, cancel } = run;
  const problems = (job?.result.updates ?? []).filter((u) => !u.ok || u.message.includes("WARNING"));
  return (
    <>
      {busy && (
        <div className="running" role="status">
          <span className="spinner" aria-hidden="true" />
          {job?.progress || "Starting"}…
          <button type="button" className="button" onClick={cancel}>
            Cancel
          </button>
        </div>
      )}
      {(error || job?.error) && (
        <p className="problem" role="alert">
          {error ?? job?.error}
        </p>
      )}
      {!busy && problems.length > 0 && (
        <ul className="problem" role="alert">
          {problems.map((update) => (
            <li key={update.ticker + update.kind}>
              {update.ticker}, {update.kind}: {update.message}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
