import { useCallback, useMemo } from "react";
import { Link } from "react-router";

import { fetchReport, type Job, type Report } from "../api";
import { decimal, dollars, percent, signedPercent } from "../format";
import { toLines } from "../report/ReportPage";
import { TimeChart } from "../report/TimeChart";
import { isActive } from "../useJob";
import { useLoad } from "../useLoad";

interface Props {
  job: Job | null;
  error: string | null;
  onCancel: () => void;
  onDownload: (tickers: string[]) => void;
}

const DOING: Record<string, string> = {
  backtest: "Running the backtest",
  validation: "Validating. This runs every version in the grid, so it can take a while",
  download: "Downloading",
};

/** What happened to the latest run. */
export function RunResult({ job, error, onCancel, onDownload }: Props) {
  if (error) {
    return (
      <p className="problem" role="alert">
        {error}
      </p>
    );
  }
  if (!job) {
    return <p className="note">Run a backtest to see how the strategy would have done.</p>;
  }
  if (isActive(job)) {
    return (
      <div className="running" role="status">
        <span className="spinner" aria-hidden="true" />
        {job.progress || DOING[job.kind] || "Running"}…
        <button type="button" className="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    );
  }
  if (job.state === "cancelled") return <p className="note">Cancelled.</p>;
  if (job.state === "failed") return <Failure job={job} onDownload={onDownload} />;
  if (job.kind === "download") {
    const failed = (job.result.updates ?? []).filter((update) => !update.ok);
    return failed.length ? (
      <ul className="problem" role="alert">
        {failed.map((update) => (
          <li key={update.ticker + update.kind}>{update.message}</li>
        ))}
      </ul>
    ) : (
      <p className="note">Downloaded.</p>
    );
  }
  return job.result.report_id ? <Success id={job.result.report_id} logs={job.result.logs ?? ""} /> : null;
}

function Failure({ job, onDownload }: { job: Job; onDownload: (tickers: string[]) => void }) {
  const missing = job.missing_tickers;
  if (missing.length) {
    return (
      <div role="alert">
        <p>
          This strategy needs data that isn't downloaded yet: <strong>{missing.join(", ")}</strong>.
        </p>
        <button type="button" className="button primary" onClick={() => onDownload(missing)}>
          Download and try again
        </button>
      </div>
    );
  }
  return (
    <pre className="problem" role="alert">
      {job.error}
    </pre>
  );
}

function Success({ id, logs }: { id: string; logs: string }) {
  const state = useLoad(useCallback((signal: AbortSignal) => fetchReport(id, signal), [id]));
  if (state.kind === "failed") {
    return (
      <p>
        The run finished. <Link to={`/backtests/${id}`}>Open the report</Link>
      </p>
    );
  }
  if (state.kind === "loading") return <p className="note">Loading the result…</p>;
  return <Brief id={id} report={state.data} logs={logs} />;
}

const wholeDollars = (value: number) => dollars(value);

function Brief({ id, report, logs }: { id: string; report: Report; logs: string }) {
  const { metrics, benchmark, series } = report;
  const lines = useMemo(() => toLines(report, series.equity, series.benchmark), [report, series]);
  const theirs = benchmark?.metrics;
  const facts = [
    ["Total return", signedPercent(metrics.total_return), theirs && signedPercent(theirs.total_return)],
    ["Return a year", signedPercent(metrics.annual_return), theirs && signedPercent(theirs.annual_return)],
    ["Sharpe ratio", decimal(metrics.sharpe), theirs && decimal(theirs.sharpe)],
    ["Worst fall", percent(metrics.max_drawdown.depth), theirs && percent(theirs.max_drawdown.depth)],
  ];
  return (
    <>
      <dl className="stats">
        {facts.map(([name, value, other]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
            {benchmark && (
              <dd className="quiet">
                {benchmark.ticker} {other}
              </dd>
            )}
          </div>
        ))}
      </dl>
      <TimeChart label="Account value over time" dates={series.dates} lines={lines} format={wholeDollars} height={260} logo />
      {report.warnings.length > 0 && (
        <div className="warnings" role="group" aria-label="Warnings">
          <ul>
            {report.warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </div>
      )}
      <p className="after-run">
        <Link to={`/backtests/${id}`}>Open the full report</Link>
      </p>
      {logs && (
        <details className="output" open>
          <summary>Printed output</summary>
          <pre>{logs}</pre>
        </details>
      )}
    </>
  );
}
