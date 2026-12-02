import { useNavigate } from "react-router";

import { fetchResults, type Report, startRun } from "../api";
import { loadForm, walkMonths } from "../editor/settings";
import { useJob } from "../useJob";
import { useLoad } from "../useLoad";
import { findSteps } from "./group";
import { StepList } from "./StepList";

type Runnable = Pick<Report, "source" | "settings" | "start" | "end"> & { benchmark: { ticker: string } | null };

/** Shows which steps exactly this code and these settings have been through. */
export function Progress({ id, report }: { id: string; report: Runnable }) {
  const navigate = useNavigate();
  const state = useLoad(fetchResults);
  const { job, error, busy, start } = useJob();
  // The report itself is what matters, so a failure here just leaves this part out.
  if (state.kind !== "ready") return null;
  const open = state.data.find((result) => result.id === id);
  if (!open) return null;

  const related = state.data.filter((r) => r.name === open.name && r.version === open.version);
  const latest = state.data.find((r) => r.name === open.name);
  const steps = { ...findSteps(related), [open.kind]: open };

  const validate = () =>
    void start(
      () =>
        startRun({
          kind: "validation",
          source: report.source,
          settings: report.settings,
          benchmark: report.benchmark?.ticker,
          // A holdout test's own dates are locked, so its validation covers everything before them.
          ...(open.kind === "backtest" && { start: report.start, end: report.end }),
          ...walkMonths(loadForm()),
        }),
      (done) => navigate(`/validation/${done.result.validation_id}`),
    );

  return (
    <section aria-label="Progress" className="progress">
      <StepList
        steps={steps}
        open={id}
        action={
          <button type="button" className="button" disabled={busy} onClick={validate}>
            {busy ? "Validating…" : "Validate"}
          </button>
        }
      />
      {latest?.version !== open.version && (
        <p className="note">This is an earlier version. The strategy or its settings have changed since.</p>
      )}
      {open.saw_holdout && (
        <p className="note">
          This backtest ran past the start of the holdout, so it isn't comparable with newer ones.
        </p>
      )}
      {(error || job?.error) && (
        <p className="problem" role="alert">
          {error ?? job?.error}
        </p>
      )}
    </section>
  );
}
