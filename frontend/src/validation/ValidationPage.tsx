import { type ReactNode, useCallback, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { fetchHoldout, fetchValidation, isNotFound, type Parameters, startRun, type Validation } from "../api";
import { day, decimal, dollars, percent, signedPercent } from "../format";
import { type Line, TimeChart } from "../report/TimeChart";
import { Progress } from "../results/Progress";
import { useJob } from "../useJob";
import { useLoad } from "../useLoad";

export function ValidationPage() {
  const { id = "" } = useParams();
  const state = useLoad(useCallback((signal: AbortSignal) => fetchValidation(id, signal), [id]));
  if (state.kind === "loading") return <p className="quiet">Loading validation…</p>;
  if (state.kind === "failed") {
    return (
      <>
        <h1>{isNotFound(state.error) ? "Validation not found" : "Can't load this validation"}</h1>
        <p className="lede">
          <Link to="/results">All results</Link>
        </p>
      </>
    );
  }
  return <ValidationView id={id} report={state.data} />;
}

const wholeDollars = (value: number) => dollars(value);

function ValidationView({ id, report }: { id: string; report: Validation }) {
  const { deflated, walk_forward: walk, bootstrap, benchmark } = report;
  return (
    <article className="report">
      <header>
        <p className="crumb">
          <Link to="/results">Results</Link>
        </p>
        <h1>{report.name}</h1>
        <p className="quiet">
          {day(report.start)} to {day(report.end)}
        </p>
        <dl className="stats large">
          <Stat name="Sharpe ratio" value={decimal(report.metrics.sharpe)}>
            {benchmark ? `${benchmark.ticker} ${decimal(benchmark.metrics.sharpe)}` : "Default parameters"}
          </Stat>
          <Stat name="Walk-forward Sharpe" value={decimal(walk?.metrics.sharpe)}>
            {walk ? "Parameters chosen on past data" : "Not run"}
          </Stat>
          <Stat name="Outperformance rate" value={percent(bootstrap.chance_of_beating_benchmark, 0)}>
            {benchmark ? `of simulations, against ${benchmark.ticker}` : "No benchmark data"}
          </Stat>
          <Stat name="Deflated Sharpe ratio" value={percent(deflated?.probability, 0)}>
            {deflated ? `confidence, after ${versions(deflated.trials)}` : "It never traded"}
          </Stat>
        </dl>
      </header>

      <Progress id={id} report={report} />

      {report.warnings.length > 0 && (
        <section className="warnings" aria-label="Warnings">
          <h2>Warnings</h2>
          <ul>
            {report.warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </section>
      )}

      <section>
        <h2>Walk-forward analysis</h2>
        <WalkForward report={report} />
      </section>

      <section>
        <h2>Bootstrap simulation</h2>
        <Range report={report} />
      </section>

      <section>
        <h2>Deflated Sharpe ratio</h2>
        <Deflated report={report} />
      </section>

      <section>
        <h2>Holdout test</h2>
        <HoldoutTest report={report} />
      </section>

      <details>
        <summary>Strategy code</summary>
        <pre>{report.source}</pre>
      </details>
    </article>
  );
}

function Stat({ name, value, children }: { name: string; value: string; children: ReactNode }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>{value}</dd>
      <dd className="quiet">{children}</dd>
    </div>
  );
}

const versions = (count: number) => (count === 1 ? "1 version" : `${count} versions`);

const months = (count: number) =>
  count % 12 === 0 ? `${count / 12} ${count === 12 ? "year" : "years"}` : `${count} ${count === 1 ? "month" : "months"}`;

export function describeParameters(parameters: Parameters): string {
  const parts = Object.entries(parameters).map(([name, value]) => `${name} ${String(value)}`);
  return parts.join(", ") || "Default";
}

function WalkForward({ report }: { report: Validation }) {
  const { walk_forward: walk, walk: lengths, benchmark } = report;
  const lines = useMemo<Line[]>(() => {
    if (!walk) return [];
    const ours = { name: "Walk-forward", values: walk.series.equity, emphasis: true };
    return walk.series.benchmark && benchmark
      ? [ours, { name: benchmark.ticker, values: walk.series.benchmark, emphasis: false }]
      : [ours];
  }, [walk, benchmark]);

  if (!walk) {
    return (
      <p className="note">
        {report.variants.length < 2 ? (
          <>
            There was nothing to choose between. Add a grid to the strategy, such as{" "}
            <code>{'grid = {"window": [50, 100, 200]}'}</code>, and validate it again.
          </>
        ) : (
          `There isn't enough history to train on ${months(lengths.train_months)} and then trade. Try shorter periods.`
        )}
      </p>
    );
  }
  const compare: [string, Validation["metrics"] | null][] = [
    ["Walk-forward", walk.metrics],
    ["Default parameters throughout", walk.default_metrics],
    [benchmark?.ticker ?? "Benchmark", walk.benchmark_metrics],
  ];
  return (
    <>
      <p className="note lead">
        Each time, the version with the best Sharpe ratio over the previous {months(lengths.train_months)} was
        chosen, then traded on {months(lengths.test_months)} of data it had never seen. This is one account
        throughout, paying to switch between versions.
      </p>
      <TimeChart label="Walk-forward account value" dates={walk.series.dates} lines={lines} format={wholeDollars} height={300} logo />
      <div className="split">
        <div>
          <h3>Performance comparison, same period</h3>
          <table>
            <thead>
              <tr>
                <th scope="col">
                  <span className="sr-only">Approach</span>
                </th>
                <th scope="col" className="number">
                  Sharpe
                </th>
                <th scope="col" className="number">
                  Per year
                </th>
                <th scope="col" className="number">
                  Worst fall
                </th>
              </tr>
            </thead>
            <tbody>
              {compare.map(
                ([name, m]) =>
                  m && (
                    <tr key={name}>
                      <th scope="row">{name}</th>
                      <td className="number">{decimal(m.sharpe)}</td>
                      <td className="number">{percent(m.annual_return)}</td>
                      <td className="number">{percent(m.max_drawdown.depth)}</td>
                    </tr>
                  ),
              )}
            </tbody>
          </table>
        </div>
        <div>
          <h3>Parameter results, full period</h3>
          <Versions report={report} />
        </div>
      </div>
      <h3>Walk-forward periods</h3>
      <div className="scroll tall">
        <table>
          <thead>
            <tr>
              <th scope="col">Trained on</th>
              <th scope="col">Traded</th>
              <th scope="col">Chosen</th>
              <th scope="col" className="number">
                Sharpe in training
              </th>
              <th scope="col" className="number">
                Sharpe when traded
              </th>
              <th scope="col" className="number">
                Return when traded
              </th>
            </tr>
          </thead>
          <tbody>
            {walk.folds.map((fold) => (
              <tr key={fold.test_start}>
                <td className="quiet">
                  {day(fold.train_start)} to {day(fold.train_end)}
                </td>
                <td>
                  {day(fold.test_start)} to {day(fold.test_end)}
                </td>
                <td>{describeParameters(fold.parameters)}</td>
                <td className="number">{decimal(fold.train_sharpe)}</td>
                <td className="number">{decimal(fold.test_sharpe)}</td>
                <td className="number">{signedPercent(fold.test_return)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="note">
        Sharpe ratios normally drop from training to trading. If most collapse or turn negative, the parameters are
        fitted to noise.
      </p>
    </>
  );
}

function Versions({ report }: { report: Validation }) {
  const rows = report.variants
    .map((variant, i) => ({ ...variant, isDefault: i === 0 }))
    .sort((a, b) => (b.metrics.sharpe ?? -Infinity) - (a.metrics.sharpe ?? -Infinity));
  return (
    <div className="scroll tall">
      <table>
        <thead>
          <tr>
            <th scope="col">Parameters</th>
            <th scope="col" className="number">
              Sharpe
            </th>
            <th scope="col" className="number">
              Per year
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={describeParameters(row.parameters)}>
              <th scope="row">
                {describeParameters(row.parameters)}
                {row.isDefault && <span className="quiet"> (default)</span>}
              </th>
              <td className="number">{decimal(row.metrics.sharpe)}</td>
              <td className="number">{percent(row.metrics.annual_return)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Range({ report }: { report: Validation }) {
  const { bootstrap: b, benchmark } = report;
  const [log, setLog] = useState(true);
  const lines = useMemo<Line[]>(
    () => [
      { name: "Actual", values: b.series.actual, emphasis: true },
      { name: "95th percentile", values: b.series.high, emphasis: false, dashed: true },
      { name: "Median", values: b.series.middle, emphasis: false },
      { name: "5th percentile", values: b.series.low, emphasis: false, dashed: true },
    ],
    [b],
  );
  const rows: [string, string[]][] = [
    ["Return a year", b.annual_return.map((v) => percent(v))],
    ["Sharpe ratio", b.sharpe.map((v) => decimal(v))],
    // Deeper falls are the lowest values, so they already come first.
    ["Worst fall", b.max_drawdown.map((v) => percent(v))],
  ];
  return (
    <>
      <div className="section-head">
        <p className="note lead">
          The strategy's daily returns were cut into blocks of about a month and reshuffled into{" "}
          {b.paths.toLocaleString("en-US")} alternative histories. It lost money in {percent(b.chance_of_loss, 0)} of them
          {benchmark && ` and ended ahead of ${benchmark.ticker} in ${percent(b.chance_of_beating_benchmark, 0)}`}.
        </p>
        <div className="toggle" role="group" aria-label="Scale">
          <button type="button" aria-pressed={!log} onClick={() => setLog(false)}>
            Linear
          </button>
          <button type="button" aria-pressed={log} onClick={() => setLog(true)}>
            Log
          </button>
        </div>
      </div>
      <TimeChart label="Range of account values" dates={b.series.dates} lines={lines} format={wholeDollars} height={300} log={log} />
      <div className="scroll spaced">
        <table>
          <thead>
            <tr>
              <th scope="col">
                <span className="sr-only">Metric</span>
              </th>
              {["5th percentile", "25th", "Median", "75th", "95th"].map((name) => (
                <th key={name} scope="col" className="number">
                  {name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(([name, values]) => (
              <tr key={name}>
                <th scope="row">{name}</th>
                {values.map((value, i) => (
                  <td key={i} className="number">
                    {value}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="note">
        Reshuffling can only reuse days that happened. It says nothing about a kind of market that isn't in the data.
      </p>
    </>
  );
}

function Deflated({ report }: { report: Validation }) {
  const { deflated, benchmark } = report;
  if (!deflated) return <p className="note">The strategy never traded, so there is nothing to test.</p>;
  return (
    <>
      <p className="finding">
        {deflated.trials === 1
          ? "Only this version has been tried, so there is nothing to correct for. "
          : `${versions(deflated.trials)} of this strategy have been tried. With no skill at all, the best of that many would be expected to show a Sharpe ratio of about ${decimal(deflated.threshold)}. `}
        This one has {decimal(deflated.sharpe)}, which gives{" "}
        <strong>
          {percent(deflated.probability, 0)} confidence that its true Sharpe ratio is above{" "}
          {deflated.trials === 1 ? "zero" : "that bar"}
        </strong>
        . 95% is the usual standard.
      </p>
      <p className="note">
        Every backtest and every grid value counts as a version, but comments and
        formatting don't. A high value doesn't show that the strategy beats {benchmark?.ticker ?? "the market"}: simply holding
        shares can pass this test too.
      </p>
    </>
  );
}

function HoldoutTest({ report }: { report: Validation }) {
  const navigate = useNavigate();
  const holdout = useLoad(fetchHoldout);
  const [ready, setReady] = useState(false);
  const { job, error, busy, start } = useJob();
  const uses = holdout.kind === "ready" ? holdout.data.uses.filter((use) => use.strategy === report.name) : [];
  const first = uses.at(-1);

  const run = () =>
    void start(
      () =>
        startRun({
          kind: "holdout",
          source: report.source,
          settings: report.settings,
          benchmark: report.benchmark?.ticker,
        }),
      (done) => navigate(`/backtests/${done.result.report_id}`),
    );

  return (
    <>
      <p className="note lead">
        Backtests and validations never use data from {day(report.holdout_start)} on. Testing there is the closest thing to
        trading the strategy for real, but it only works once. If you change the strategy because of the result, the
        holdout is no longer unseen.
      </p>
      {first && (
        <p className="warnings">
          {report.name} has already been tested on the holdout {uses.length === 1 ? "once" : `${uses.length} times`},
          first on {day(first.time)}. Another look counts for less.
        </p>
      )}
      <div className="form">
        <label className="choice">
          <input type="checkbox" checked={ready} onChange={(event) => setReady(event.target.checked)} />
          <span>I've finished changing this strategy, and this look will be recorded</span>
        </label>
        <button type="button" className="button primary" disabled={!ready || busy} onClick={run}>
          {busy ? "Testing…" : "Test on the holdout"}
        </button>
      </div>
      {(error || job?.error) && (
        <p className="problem" role="alert">
          {error ?? job?.error}
        </p>
      )}
    </>
  );
}
