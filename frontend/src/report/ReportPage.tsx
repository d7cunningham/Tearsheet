import { useCallback, useState } from "react";
import { Link, NavLink, useNavigate, useParams } from "react-router";

import {
  deleteReport,
  fetchForwardTests,
  fetchReport,
  fetchResults,
  type ForwardSummary,
  isNotFound,
  type Report,
  startForwardTest,
  tradesUrl,
} from "../api";
import { DeleteButton } from "../DeleteButton";
import { day, decimal, dollars, percent, signedPercent } from "../format";
import { JobStatus } from "../JobStatus";
import { Stat, toneOf } from "../parts";
import { useJob } from "../useJob";
import { useLoad } from "../useLoad";
import { OutOfSample } from "./OutOfSample";
import { ReportBody } from "./Performance";
import { Robustness } from "./Robustness";

const TABS = [
  ["", "Performance"],
  ["robustness", "Robustness"],
  ["out-of-sample", "Out-of-sample"],
] as const;

export function ReportPage() {
  const { id = "" } = useParams();
  const state = useLoad(useCallback((signal: AbortSignal) => fetchReport(id, signal), [id]));

  if (state.kind === "loading") return <p className="quiet">Loading report…</p>;
  if (state.kind === "failed") {
    return (
      <>
        <h1>{isNotFound(state.error) ? "Report not found" : "Can't load this report"}</h1>
        <p className="lede">
          {isNotFound(state.error)
            ? "It may have been deleted from the storage folder."
            : "Check that the backend is running, then reload the page."}
        </p>
        <p>
          <Link to="/backtester">All backtests</Link>
        </p>
      </>
    );
  }
  return <ReportView key={id} id={id} loaded={state.data} />;
}

function ReportView({ id, loaded }: { id: string; loaded: Report }) {
  const [report, setReport] = useState(loaded);
  const { tab = "" } = useParams();
  const navigate = useNavigate();
  const { metrics, benchmark, series, settings, robustness, out_of_sample: later } = report;
  const checks = robustness?.reason === null ? robustness : undefined;

  return (
    <article className="report">
      <header className="quote">
        <div className="section-head">
          <div>
            <p className="crumb">
              <Link to="/backtester">Backtester</Link>
            </p>
            <h1>{report.name}</h1>
          </div>
          <div className="actions">
            <ForwardButton id={id} />
            <DeleteButton
              name={`backtest of ${report.name}`}
              onDelete={() => deleteReport(id)}
              onDeleted={() => navigate("/backtester")}
            />
          </div>
        </div>
        <p className="hero">{dollars(series.equity.at(-1) ?? 0)}</p>
        <p className="hero-detail">
          <strong className={toneOf(metrics.total_return)}>{signedPercent(metrics.total_return)}</strong> from{" "}
          {dollars(settings.initial_cash)}, {day(report.start)} to {day(report.end)}
        </p>
        <dl className="stats">
          <Stat name="Return a year" value={signedPercent(metrics.annual_return)} tone={toneOf(metrics.annual_return)}>
            {benchmark && `${benchmark.ticker} ${signedPercent(benchmark.metrics.annual_return)}`}
          </Stat>
          <Stat name="Sharpe ratio" value={decimal(metrics.sharpe)}>
            {benchmark && `${benchmark.ticker} ${decimal(benchmark.metrics.sharpe)}`}
          </Stat>
          <Stat name="Worst fall" value={percent(metrics.max_drawdown.depth)}>
            {benchmark && `${benchmark.ticker} ${percent(benchmark.metrics.max_drawdown.depth)}`}
          </Stat>
          <Stat name="Walk-forward Sharpe" value={decimal(checks?.walk_forward?.metrics.sharpe)}>
            Parameters chosen on past data
          </Stat>
          <Stat name="Probabilistic Sharpe ratio" value={percent(checks?.probabilistic?.probability, 0)}>
            Confidence that it is above zero
          </Stat>
          <Stat name="Out-of-sample Sharpe" value={decimal(later?.metrics.sharpe)}>
            {later ? `Since ${day(later.start)}` : "Not tested yet"}
          </Stat>
        </dl>
      </header>

      <nav className="tabs" aria-label="Report">
        {TABS.map(([path, name]) => (
          <NavLink key={name} to={`/backtests/${id}${path && `/${path}`}`} end>
            {name}
          </NavLink>
        ))}
      </nav>

      {tab === "" && <ReportBody report={report} tradesHref={tradesUrl(id)} />}
      {tab === "robustness" && <Robustness report={report} />}
      {/* The key reloads the count of earlier tests after another one. */}
      {tab === "out-of-sample" && (
        <OutOfSample key={report.out_of_sample?.created} id={id} report={report} onTested={setReport} />
      )}
      {!TABS.some(([path]) => path === tab) && <p className="note">There is no such part of the report.</p>}
    </article>
  );
}

/** The running test of one version of a strategy, or else its latest stopped one. */
export function findForward(tests: ForwardSummary[], version: string | undefined): ForwardSummary | undefined {
  const same = tests.filter((test) => test.version !== undefined && test.version === version);
  return same.find((test) => test.status === "running") ?? same[0];
}

/** Starts a forward test of exactly this code and these settings, or opens the one that exists. */
function ForwardButton({ id }: { id: string }) {
  const navigate = useNavigate();
  const results = useLoad(fetchResults);
  const tests = useLoad(fetchForwardTests);
  const run = useJob();
  // The report itself is what matters, so a failure here just leaves this out.
  if (results.kind !== "ready" || tests.kind !== "ready") return null;
  const test = findForward(tests.data.tests, results.data.find((result) => result.id === id)?.version);
  if (test?.status === "running") {
    return (
      <Link className="button" to={`/forward/${test.id}`}>
        Open forward test
      </Link>
    );
  }
  return (
    <>
      <JobStatus run={run} />
      {!run.busy && (
        <button
          type="button"
          className="button primary"
          onClick={() =>
            void run.start(
              () => startForwardTest(id),
              (done) => navigate(`/forward/${done.result.forward_id}`),
            )
          }
        >
          Start forward test
        </button>
      )}
    </>
  );
}
