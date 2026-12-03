import { useCallback, useState } from "react";
import { Link } from "react-router";

import { fetchForwardTests, type ForwardSummary, updateForwardTests } from "../api";
import { day, dollars, signedPercent } from "../format";
import { JobStatus } from "../JobStatus";
import { useJob } from "../useJob";
import { useLoad } from "../useLoad";

export function ForwardPage() {
  const [version, setVersion] = useState(0);
  // oxlint-disable-next-line react-hooks/exhaustive-deps
  const state = useLoad(useCallback((signal: AbortSignal) => fetchForwardTests(signal), [version]));
  const run = useJob();
  const tests = state.kind === "ready" ? state.data.tests : [];
  const deleted = state.kind === "ready" ? state.data.deleted : [];

  return (
    <>
      <h1>Forward tests</h1>
      <p className="lede">Frozen strategies, trading on paper as new prices arrive.</p>
      {state.kind === "failed" && <p className="note">Can't load the tests. Check that the backend is running.</p>}
      {state.kind === "ready" && tests.length === 0 && (
        <p className="note">
          None yet. Open a backtest from <Link to="/results">Results</Link> and choose Start forward test.
        </p>
      )}
      {tests.length > 0 && (
        <>
          <div className="scroll">
            <table className="reports">
              <thead>
                <tr>
                  <th scope="col">Strategy</th>
                  <th scope="col">Status</th>
                  <th scope="col">Started</th>
                  <th scope="col">Last day</th>
                  <th scope="col" className="number">
                    Days
                  </th>
                  <th scope="col" className="number">
                    Value
                  </th>
                  <th scope="col" className="number">
                    Return
                  </th>
                </tr>
              </thead>
              <tbody>
                {tests.map((test) => (
                  <TestRow key={test.id} test={test} />
                ))}
              </tbody>
            </table>
          </div>
          <p className="actions spaced">
            <button
              type="button"
              className="button"
              disabled={run.busy}
              onClick={() => void run.start(updateForwardTests, () => setVersion((old) => old + 1))}
            >
              Update now
            </button>
            <span className="hint">
              Updates happen by themselves after each market close while the app is running.
            </span>
          </p>
          <JobStatus run={run} />
        </>
      )}
      {deleted.length > 0 && (
        <section className="after">
          <h2>Deleted tests</h2>
          <p className="note">Kept on record, so that a good result can't be picked from many without showing.</p>
          <table>
            <tbody>
              {deleted.map((row) => (
                <tr key={row.id}>
                  <th scope="row">{row.strategy}</th>
                  <td className="number quiet">Started {day(row.time)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </>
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
      <td className="number">{signedPercent(test.total_return, 2)}</td>
    </tr>
  );
}
