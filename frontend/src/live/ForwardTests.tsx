import { useCallback, useState } from "react";
import { Link } from "react-router";

import { fetchForwardTests, type ForwardSummary, updateForwardTests } from "../api";
import { day, dollars, signedPercent } from "../format";
import { JobStatus } from "../JobStatus";
import { Headings, toneOf } from "../parts";
import { useJob } from "../useJob";
import { useLoad } from "../useLoad";

export function ForwardTests() {
  const [version, setVersion] = useState(0);
  // oxlint-disable-next-line react-hooks/exhaustive-deps
  const state = useLoad(useCallback((signal: AbortSignal) => fetchForwardTests(signal), [version]));
  const run = useJob();
  const tests = state.kind === "ready" ? state.data.tests : [];
  const deleted = state.kind === "ready" ? state.data.deleted : [];

  return (
    <section>
      <div className="section-head">
        <h2>Forward tests</h2>
        {tests.length > 0 && (
          <button
            type="button"
            className="button"
            disabled={run.busy}
            onClick={() => void run.start(updateForwardTests, () => setVersion((old) => old + 1))}
          >
            Update now
          </button>
        )}
      </div>
      <p className="note lead">
        A frozen strategy, trading on paper with prices that didn't exist when it was written. It updates after each
        market close while the app is running.
      </p>
      <JobStatus run={run} />
      {state.kind === "failed" && <p className="note">Can't load the tests. Check that the backend is running.</p>}
      {state.kind === "ready" && tests.length === 0 && (
        <p className="note">None yet. Open a backtest and choose Start forward test.</p>
      )}
      {tests.length > 0 && (
        <div className="scroll">
          <table>
            <Headings names={["Strategy", "Status", "Started", "Last day", "Days", "Value", "Return"]} text={[0, 1, 2, 3]} />
            <tbody>
              {tests.map((test) => (
                <TestRow key={test.id} test={test} />
              ))}
            </tbody>
          </table>
        </div>
      )}
      {deleted.length > 0 && (
        <p className="note">
          Deleted, but kept on record so that a good result can't be picked from many without showing:{" "}
          {deleted.map((row) => `${row.strategy} (started ${day(row.time)})`).join(", ")}.
        </p>
      )}
    </section>
  );
}

const STATUS = { running: "Running", stopped: "Stopped", altered: "Record altered" };

function TestRow({ test }: { test: ForwardSummary }) {
  return (
    <tr>
      <th scope="row">
        <Link to={`/forward/${test.id}`}>{test.name ?? test.id}</Link>
      </th>
      <td className={test.status === "altered" || test.problem ? "loss" : ""}>
        {test.status === "running" && test.problem ? "Last update failed" : STATUS[test.status]}
      </td>
      <td>{test.started ? day(test.started) : "–"}</td>
      <td>{test.last_day ? day(test.last_day) : "–"}</td>
      <td className="number">{test.days ?? "–"}</td>
      <td className="number">{test.equity === undefined ? "–" : dollars(test.equity)}</td>
      <td className={`number ${toneOf(test.total_return)}`}>{signedPercent(test.total_return, 2)}</td>
    </tr>
  );
}
