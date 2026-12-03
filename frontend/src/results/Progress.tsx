import { useNavigate } from "react-router";

import { fetchForwardTests, fetchResults, type Report, type Result, startForwardTest, startRun } from "../api";
import { loadForm, walkMonths } from "../editor/settings";
import { useJob } from "../useJob";
import { useLoad } from "../useLoad";
import { findForward, findSteps } from "./group";
import { StepList } from "./StepList";

type Runnable = Pick<Report, "source" | "settings" | "start" | "end"> & { benchmark: { ticker: string } | null };

/** Shows which steps exactly this code and these settings have been through. */
export function Progress({ id, report }: { id: string; report: Runnable }) {
  const navigate = useNavigate();
  const state = useLoad(fetchResults);
  const tests = useLoad(fetchForwardTests);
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

  // What to expect comes from a long test. A holdout is too short, so there an earlier step is used.
  const basis = open.kind === "holdout" ? (steps.validation ?? steps.backtest) : open;
  const deploy = (from: Result) =>
    void start(
      () => startForwardTest(from.kind === "validation" ? "validation" : "backtest", from.id),
      (done) => navigate(`/forward/${done.result.forward_id}`),
    );

  return (
    <section aria-label="Progress" className="progress">
      <StepList
        steps={steps}
        open={id}
        forward={tests.kind === "ready" ? findForward(tests.data.tests, open.version) : undefined}
        validate={
          <button type="button" className="button" disabled={busy} onClick={validate}>
            {busy && job?.kind === "validation" ? "Validating…" : "Validate"}
          </button>
        }
        startForward={
          tests.kind === "ready" &&
          basis && (
            <button type="button" className="button" disabled={busy} onClick={() => deploy(basis)}>
              {busy && job?.kind === "daily" ? "Starting…" : "Start forward test"}
            </button>
          )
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
