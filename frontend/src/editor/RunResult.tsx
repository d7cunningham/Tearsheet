import { useCallback, useMemo } from "react";
import { Link } from "react-router";

import { fetchReport, type Job, type Report } from "../api";
import { decimal, dollars, percent, signedPercent } from "../format";
import { Stat, toneOf, Warnings } from "../parts";
import { toLines } from "../report/Performance";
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
  const checks = report.robustness?.reason === null ? report.robustness : undefined;
  return (
    <>
      <div className="section-head">
        <h2>Result</h2>
        <Link className="button" to={`/backtests/${id}`}>
          Open the full report
        </Link>
      </div>
      <dl className="stats">
        <Stat name="Total return" value={signedPercent(metrics.total_return)} tone={toneOf(metrics.total_return)}>
          {theirs && `${benchmark.ticker} ${signedPercent(theirs.total_return)}`}
        </Stat>
        <Stat name="Return a year" value={signedPercent(metrics.annual_return)} tone={toneOf(metrics.annual_return)}>
          {theirs && `${benchmark.ticker} ${signedPercent(theirs.annual_return)}`}
        </Stat>
        <Stat name="Sharpe ratio" value={decimal(metrics.sharpe)}>
          {theirs && `${benchmark.ticker} ${decimal(theirs.sharpe)}`}
        </Stat>
        <Stat name="Worst fall" value={percent(metrics.max_drawdown.depth)}>
          {theirs && `${benchmark.ticker} ${percent(theirs.max_drawdown.depth)}`}
        </Stat>
        <Stat name="Walk-forward Sharpe" value={decimal(checks?.walk_forward?.metrics.sharpe)} />
        <Stat name="Probabilistic Sharpe ratio" value={percent(checks?.probabilistic?.probability, 0)} />
      </dl>
      <TimeChart label="Account value over time" dates={series.dates} lines={lines} format={wholeDollars} height={260} logo />
      <Warnings items={report.warnings} />
      {logs && (
        <details className="output" open>
          <summary>Printed output</summary>
          <pre>{logs}</pre>
        </details>
      )}
    </>
  );
}
