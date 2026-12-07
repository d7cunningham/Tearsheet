import { useMemo, useState } from "react";

import type { Parameters, Report, Robustness as Checks } from "../api";
import { day, decimal, dollars, percent, signedPercent } from "../format";
import { Headings, ScaleToggle } from "../parts";
import { type Line, TimeChart } from "./TimeChart";

const wholeDollars = (value: number) => dollars(value);

/** Checks on whether a backtest is likely to be real. They run with every backtest. */
export function Robustness({ report: { robustness: checks, settings } }: { report: Report }) {
  if (!checks || checks.reason !== null) {
    return (
      <section>
        <h2>Robustness checks</h2>
        <p className="note">
          {checks
            ? `They couldn't run: ${checks.reason}.`
            : "This backtest is from before the checks were a part of every run. Run the strategy again to get them."}
        </p>
      </section>
    );
  }
  return (
    <>
      <section>
        <h2>Walk-forward analysis</h2>
        <WalkForward checks={checks} />
      </section>
      <section>
        <h2>Bootstrap simulation</h2>
        <Range checks={checks} />
      </section>
      <section>
        <h2>Probabilistic Sharpe ratio</h2>
        <Probabilistic checks={checks} />
      </section>
      {checks.costs && (
        <section>
          <h2>Trading costs</h2>
          <Costs checks={checks} costs={checks.costs} settings={settings} />
        </section>
      )}
    </>
  );
}

const versions = (count: number) => (count === 1 ? "1 version" : `${count} versions`);

const months = (count: number) =>
  count % 12 === 0 ? `${count / 12} ${count === 12 ? "year" : "years"}` : `${count} ${count === 1 ? "month" : "months"}`;

export function describeParameters(parameters: Parameters): string {
  const parts = Object.entries(parameters).map(([name, value]) => `${name} ${String(value)}`);
  return parts.join(", ") || "Default";
}

function WalkForward({ checks }: { checks: Checks }) {
  const { walk_forward: walk, walk: lengths, benchmark } = checks;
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
        {checks.variants.length < 2 ? (
          <>
            There was nothing to choose between. Add a grid to the strategy, such as{" "}
            <code>{'grid = {"window": [50, 100, 200]}'}</code>, and run it again.
          </>
        ) : (
          `There isn't enough history to train on ${months(lengths.train_months)} and then trade. Try shorter periods.`
        )}
      </p>
    );
  }
  const compare: [string, Checks["metrics"] | null][] = [
    ["Walk-forward", walk.metrics],
    ["Default parameters throughout", walk.default_metrics],
    [benchmark?.ticker ?? "Benchmark", walk.benchmark_metrics],
  ];
  return (
    <>
      <p className="note lead">
        Each time, the version with the best Sharpe ratio over the previous {months(lengths.train_months)} was chosen,
        then traded on {months(lengths.test_months)} of data it had never seen. This is one account throughout, paying to
        switch between versions.
      </p>
      <TimeChart
        label="Walk-forward account value"
        dates={walk.series.dates}
        lines={lines}
        format={wholeDollars}
        height={300}
        logo
      />
      <div className="pair">
        <div>
          <h3>Performance comparison, same period</h3>
          <table>
            <Headings names={["Approach", "Sharpe", "Per year", "Worst fall"]} />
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
          <Versions checks={checks} />
        </div>
      </div>
      <h3>Walk-forward periods</h3>
      <div className="scroll tall">
        <table>
          <Headings
            names={["Trained on", "Traded", "Chosen", "Sharpe in training", "Sharpe when traded", "Return when traded"]}
            text={[0, 1, 2]}
          />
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

function Versions({ checks }: { checks: Checks }) {
  const rows = checks.variants
    .map((variant, i) => ({ ...variant, isDefault: i === 0 }))
    .sort((a, b) => (b.metrics.sharpe ?? -Infinity) - (a.metrics.sharpe ?? -Infinity));
  return (
    <div className="scroll tall">
      <table>
        <Headings names={["Parameters", "Sharpe", "Per year"]} />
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

function Range({ checks }: { checks: Checks }) {
  const { bootstrap: b, benchmark } = checks;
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
        <ScaleToggle log={log} onChange={setLog} />
      </div>
      <TimeChart label="Range of account values" dates={b.series.dates} lines={lines} format={wholeDollars} height={300} log={log} />
      <div className="scroll spaced">
        <table>
          <Headings names={["Metric", "5th percentile", "25th", "Median", "75th", "95th"]} />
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

function Probabilistic({ checks: { probabilistic: sure, benchmark } }: { checks: Checks }) {
  if (sure === undefined) return <p className="note">Run the strategy again to get this. It replaced another measure.</p>;
  if (sure === null) return <p className="note">The strategy never traded, so there is nothing to test.</p>;
  return (
    <>
      <p className="finding">
        The Sharpe ratio of {decimal(sure.sharpe)} gives{" "}
        <strong>{percent(sure.probability, 0)} confidence that the true one is above zero</strong>
        {benchmark && sure.benchmark_probability !== null && (
          <>
            , and {percent(sure.benchmark_probability, 0)} that it is above the {decimal(sure.benchmark_sharpe)} of{" "}
            {benchmark.ticker}
          </>
        )}
        . 95% is the usual standard.
      </p>
      <p className="note">
        It allows for the length of the record and for sudden losses. It doesn't allow for trying many ideas and keeping
        the best, and {versions(sure.versions)} of this strategy {sure.versions === 1 ? "has" : "have"} been tried.
      </p>
    </>
  );
}

function Costs({
  checks,
  costs,
  settings,
}: {
  checks: Checks;
  costs: NonNullable<Checks["costs"]>;
  settings: Report["settings"];
}) {
  const own = settings.costs.spread_bps / 2 + settings.costs.slippage_bps;
  const rows = [
    ...costs.filter((row) => row.cost_bps !== own).map((row) => ({ ...row, own: false })),
    { cost_bps: own, metrics: checks.metrics, own: true },
  ].sort((a, b) => a.cost_bps - b.cost_bps);
  return (
    <>
      <div className="scroll">
        <table>
          <Headings names={["Cost of each trade", "Sharpe", "Per year", "Worst fall"]} />
          <tbody>
            {rows.map((row) => (
              <tr key={row.cost_bps}>
                <th scope="row">
                  {row.cost_bps} bp, or {dollars(row.cost_bps)} on $10,000
                  {row.own && <span className="quiet"> (this backtest)</span>}
                </th>
                <td className="number">{decimal(row.metrics.sharpe)}</td>
                <td className="number">{percent(row.metrics.annual_return)}</td>
                <td className="number">{percent(row.metrics.max_drawdown.depth)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="note">
        Real costs can't be known in advance. Large companies and big funds cost about 1 to 5 bp a trade, and small
        companies 25 bp or more. A strategy that only works at the lowest costs isn't worth trading.
      </p>
    </>
  );
}
