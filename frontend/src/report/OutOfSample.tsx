import { useMemo } from "react";

import { fetchHoldout, fetchReport, type Metrics, type Report, startOutOfSample } from "../api";
import { day, decimal, dollars, percent, signedPercent } from "../format";
import { JobStatus } from "../JobStatus";
import { Headings, Warnings } from "../parts";
import { useJob } from "../useJob";
import { useLoad } from "../useLoad";
import { toLines } from "./Performance";
import { TimeChart } from "./TimeChart";

interface Props {
  id: string;
  report: Report;
  onTested: (report: Report) => void;
}

/** The final stretch of data, which is kept away from every ordinary backtest. */
export function OutOfSample({ id, report, onTested }: Props) {
  const holdout = useLoad(fetchHoldout);
  const run = useJob();
  const found = report.out_of_sample;
  const uses = holdout.kind === "ready" ? holdout.data.uses.filter((use) => use.strategy === report.name) : [];
  const from = holdout.kind === "ready" ? day(holdout.data.start) : "the last period";
  const before = uses.length === 1 ? "once" : `${uses.length} times`;

  return (
    <>
      {found && <Result report={report} found={found} />}
      <section>
        <h2>{found ? "Test again" : "Out-of-sample test"}</h2>
        <p className="note lead">
          Backtests never see data from {from} on. This runs the finished strategy there, which is the closest thing to
          trading it for real. It works best once: if you change the strategy because of the result, that data is no
          longer unseen. Every run is recorded.
        </p>
        {uses.length > 0 && (
          <p className="note lead">
            {report.name} has been tested there {before}, first on {day(uses.at(-1)?.time ?? "")}.
          </p>
        )}
        <button
          type="button"
          className={`button ${found ? "" : "primary"}`}
          disabled={run.busy || holdout.kind !== "ready"}
          onClick={() =>
            void run.start(
              () => startOutOfSample(id),
              () => void fetchReport(id).then(onTested, () => location.reload()),
            )
          }
        >
          Test on {from} to now
        </button>
        <JobStatus run={run} />
      </section>
    </>
  );
}

const wholeDollars = (value: number) => dollars(value);

function Result({ report, found }: { report: Report; found: NonNullable<Report["out_of_sample"]> }) {
  const { benchmark, series } = found;
  const lines = useMemo(
    () => toLines({ name: report.name, benchmark }, series.equity, series.benchmark),
    [report.name, benchmark, series],
  );
  const rows: [string, (m: Metrics) => string][] = [
    ["Return a year", (m) => signedPercent(m.annual_return)],
    ["Volatility", (m) => percent(m.volatility)],
    ["Sharpe ratio", (m) => decimal(m.sharpe)],
    ["Worst fall", (m) => percent(m.max_drawdown.depth)],
  ];
  return (
    <>
      <Warnings items={found.warnings} />
      <section>
        <h2>Account value out of sample</h2>
        <TimeChart
          label="Account value out of sample"
          dates={series.dates}
          lines={lines}
          format={wholeDollars}
          height={300}
          logo
        />
      </section>
      <section>
        <h2>Backtest against out-of-sample</h2>
        <div className="scroll">
          <table>
            <Headings
              names={[
                "Metric",
                "Backtest",
                "Out-of-sample",
                ...(benchmark ? [`${benchmark.ticker} out-of-sample`] : []),
              ]}
            />
            <tbody>
              {rows.map(([name, value]) => (
                <tr key={name}>
                  <th scope="row">{name}</th>
                  <td className="number quiet">{value(report.metrics)}</td>
                  <td className="number">{value(found.metrics)}</td>
                  {benchmark && <td className="number quiet">{value(benchmark.metrics)}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="note">
          The backtest covers {day(report.start)} to {day(report.end)}, and the test {day(found.start)} to{" "}
          {day(found.end)}. Some drop is normal. A short period can also look good or bad by luck alone.
        </p>
      </section>
    </>
  );
}
