import { useCallback, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import {
  deleteForwardTest,
  explainError,
  fetchForwardTest,
  type ForwardSummary,
  type ForwardTest,
  isNotFound,
  type Metrics,
  stopForwardTest,
} from "../api";
import { DeleteButton } from "../DeleteButton";
import { day, decimal, dollars, percent, signedPercent } from "../format";
import { Fact } from "../parts";
import { ReportBody } from "../report/Performance";
import { type Line, TimeChart } from "../report/TimeChart";
import { useLoad } from "../useLoad";

export function ForwardTestPage() {
  const { id = "" } = useParams();
  const [version, setVersion] = useState(0);
  const navigate = useNavigate();
  // oxlint-disable-next-line react-hooks/exhaustive-deps
  const state = useLoad(useCallback((signal: AbortSignal) => fetchForwardTest(id, signal), [id, version]));
  if (state.kind === "loading") return <p className="quiet">Loading test…</p>;
  if (state.kind === "failed") {
    return (
      <>
        <h1>{isNotFound(state.error) ? "Forward test not found" : "Can't load this test"}</h1>
        <p className="lede">
          <Link to="/backtester">All forward tests</Link>
        </p>
      </>
    );
  }
  const test = state.data;
  const remove = (
    <DeleteButton
      name={`forward test ${test.name ?? id}`}
      onDelete={() => deleteForwardTest(id)}
      onDeleted={() => navigate("/backtester")}
    />
  );
  if (!isIntact(test)) {
    return (
      <article className="report">
        <h1>Record altered</h1>
        <p className="problem" role="alert">
          {test.problem}. The test can't be trusted or continued.
        </p>
        <p className="spaced">{remove}</p>
      </article>
    );
  }
  return (
    <article className="report">
      <header className="quote">
        <p className="crumb">
          <Link to="/backtester">Backtester</Link>
        </p>
        <h1>{test.name}</h1>
        <p className="quiet">
          Forward test, {test.status === "running" ? "running" : "stopped"}, from {day(test.first_day)}
          {test.last_day && ` to ${day(test.last_day)}`}
        </p>
        <p className="hero">{dollars(test.equity)}</p>
        <p className="hero-detail">
          <strong className={test.total_return < 0 ? "loss" : "gain"}>{signedPercent(test.total_return, 2)}</strong>{" "}
          after {test.days} trading {test.days === 1 ? "day" : "days"} on record.
        </p>
      </header>
      {test.problem && (
        <p className="problem" role="alert">
          The last update failed, and will be tried again: {test.problem}
        </p>
      )}
      <Comparison test={test} />
      <Orders test={test} />
      {test.report && <ReportBody report={test.report} />}
      <Record test={test} />
      <section>
        <h2>End this test</h2>
        <p className="note">
          Stopping keeps the record but can't be undone. Deleting removes it, though the list will still show that the
          test existed.
        </p>
        <p className="actions spaced">
          {test.status === "running" && <StopButton id={id} onStopped={() => setVersion((old) => old + 1)} />}
          {remove}
        </p>
      </section>
    </article>
  );
}

const isIntact = (test: ForwardTest | ForwardSummary): test is ForwardTest => test.status !== "altered";
const wholeDollars = (value: number) => dollars(value);

function Comparison({ test }: { test: ForwardTest }) {
  const { expected, report } = test;
  const lines = useMemo<Line[]>(
    () => [
      { name: "Actual", values: report?.series.equity ?? [], emphasis: true },
      { name: "Expected", values: expected.middle, emphasis: false },
      { name: "Low", values: expected.low, emphasis: false, dashed: true },
      { name: "High", values: expected.high, emphasis: false, dashed: true },
    ],
    [expected, report],
  );
  if (!report) {
    return (
      <section>
        <h2>Actual against expected</h2>
        <p className="note">The comparison starts after the next trading day.</p>
      </section>
    );
  }
  const last = test.equity;
  const low = expected.low.at(-1) ?? 0;
  const high = expected.high.at(-1) ?? 0;
  const rows: [string, (m: Metrics) => string, string][] = [
    ["Return a year", (m) => percent(m.annual_return), percent(expected.annual_return)],
    ["Volatility", (m) => percent(m.volatility), percent(expected.volatility)],
    ["Sharpe ratio", (m) => decimal(m.sharpe), decimal(expected.sharpe)],
    ["Worst fall", (m) => percent(m.max_drawdown.depth), percent(expected.max_drawdown)],
  ];
  return (
    <section>
      <h2>Actual against expected</h2>
      <p className="finding">
        {last < low
          ? "The account is below the range the backtest implies. That should happen about once in 20 times by chance."
          : last > high
            ? "The account is above the range the backtest implies. That should happen about once in 20 times by chance."
            : "The account is inside the range the backtest implies."}
        {test.days < 60 && " It is too early to say much."}
      </p>
      <TimeChart
        label="Account value against the range expected from the backtest"
        dates={report.series.dates}
        lines={lines}
        format={wholeDollars}
        height={300}
      />
      <table className="spaced">
        <thead>
          <tr>
            <th scope="col">
              <span className="sr-only">Metric</span>
            </th>
            <th scope="col" className="number">
              Forward test
            </th>
            <th scope="col" className="number">
              Backtest
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([name, actual, claimed]) => (
            <tr key={name}>
              <th scope="row">{name}</th>
              <td className="number">{test.days < 60 ? "–" : actual(report.metrics)}</td>
              <td className="number quiet">{claimed}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="note">
        The backtest covered {day(expected.start)} to {day(expected.end)}. On any one day, 90% of outcomes should fall
        between low and high if its return and volatility were right.
        {test.days < 60 && " Yearly figures appear after 60 trading days."}
      </p>
    </section>
  );
}

function Orders({ test }: { test: ForwardTest }) {
  const waiting = Object.entries(test.waiting);
  if (test.status !== "running") return null;
  return (
    <section>
      <h2>Next orders</h2>
      {waiting.length === 0 ? (
        <p className="note">Nothing to trade at the next open.</p>
      ) : (
        <dl className="facts">
          {waiting.map(([ticker, order]) => (
            <Fact key={ticker} name={ticker} value={order} />
          ))}
        </dl>
      )}
    </section>
  );
}

function Record({ test }: { test: ForwardTest }) {
  return (
    <section>
      <h2>Decision log</h2>
      <p className="note">
        Every entry contains the hash of the one before, so changing any of them shows.{" "}
        {test.late > 0
          ? `${test.late} of the decisions were logged after the next open, and filled at the first one after that.`
          : "Every decision was logged before the next market open."}
      </p>
      <div className="scroll tall spaced">
        <table>
          <thead>
            <tr>
              <th scope="col">Close of</th>
              <th scope="col">Logged</th>
              <th scope="col">Orders</th>
              <th scope="col" className="number">
                Account
              </th>
              <th scope="col">Hash</th>
            </tr>
          </thead>
          <tbody>
            {test.decisions.map((decision) => (
              <tr key={decision.hash}>
                <td>{day(decision.day)}</td>
                <td>
                  {new Date(decision.logged).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })}
                  {decision.late && <span className="quiet"> (late)</span>}
                </td>
                <td className="wrap">
                  {Object.entries(decision.orders)
                    .map(([ticker, order]) => `${ticker}: ${order}`)
                    .join(", ") || "Hold cash"}
                </td>
                <td className="number">{dollars(decision.equity)}</td>
                <td className="quiet">
                  <code>{decision.hash.slice(0, 8)}</code>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="note">
        Latest hash of {test.entries} entries: <code className="hash">{test.head}</code>. Someone with access to the file
        could rewrite all of it, so to prove it later, put this hash somewhere dated that you don't control, such as a
        pushed git commit.
      </p>
    </section>
  );
}

function StopButton({ id, onStopped }: { id: string; onStopped: () => void }) {
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!asking) {
    return (
      <button type="button" className="button" onClick={() => setAsking(true)}>
        Stop test
      </button>
    );
  }
  return (
    <>
      <button type="button" className="button" autoFocus onClick={() => setAsking(false)}>
        Keep running
      </button>
      <button
        type="button"
        className="button"
        onClick={() => stopForwardTest(id).then(onStopped, (problem: unknown) => setError(explainError(problem)))}
      >
        Stop for good
      </button>
      {error && <span role="alert">{error}</span>}
    </>
  );
}
