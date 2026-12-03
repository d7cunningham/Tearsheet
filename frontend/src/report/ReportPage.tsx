import { useCallback, useMemo, useState } from "react";
import { Link, useParams } from "react-router";

import { fetchReport, isNotFound, type Metrics, type Report, tradesUrl } from "../api";
import { day, decimal, dollars, percent, shares, signedPercent } from "../format";
import { Progress } from "../results/Progress";
import { useLoad } from "../useLoad";
import { Factors } from "./Factors";
import { MonthlyReturns } from "./MonthlyReturns";
import { type Line, TimeChart } from "./TimeChart";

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
          <Link to="/results">All results</Link>
        </p>
      </>
    );
  }
  return <ReportView id={id} report={state.data} />;
}

const wholeDollars = (value: number) => dollars(value);
const wholePercent = (value: number) => percent(value);

export function ReportView({ id, report }: { id: string; report: Report }) {
  const { metrics, benchmark, series, settings } = report;
  const final = series.equity.at(-1) ?? 0;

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
        <p className="hero">{dollars(final)}</p>
        <p className="hero-detail">
          <strong className={metrics.total_return < 0 ? "loss" : "gain"}>
            {signedPercent(metrics.total_return)}
          </strong>{" "}
          from {dollars(settings.initial_cash)}, or {signedPercent(metrics.annual_return)} a year
          {benchmark &&
            `. ${benchmark.ticker} returned ${signedPercent(benchmark.metrics.annual_return)} a year`}
          .
        </p>
      </header>

      <Progress id={id} report={report} />
      <ReportBody report={report} tradesHref={tradesUrl(id)} />
    </article>
  );
}

/** Everything below the headline. Forward tests and paper portfolios show it too. */
export function ReportBody({ report, tradesHref }: { report: Report; tradesHref?: string }) {
  const { benchmark, series, activity, settings } = report;
  const [log, setLog] = useState(false);

  const equity = useMemo(
    () => toLines(report, series.equity, series.benchmark),
    [report, series.equity, series.benchmark],
  );
  const drawdown = useMemo(
    () => toLines(report, series.drawdown, series.benchmark_drawdown),
    [report, series.drawdown, series.benchmark_drawdown],
  );

  return (
    <>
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
        <div className="section-head">
          <h2>Account value</h2>
          <div className="toggle" role="group" aria-label="Scale">
            <button type="button" aria-pressed={!log} onClick={() => setLog(false)}>
              Linear
            </button>
            <button type="button" aria-pressed={log} onClick={() => setLog(true)}>
              Log
            </button>
          </div>
        </div>
        <TimeChart
          label="Account value over time"
          dates={series.dates}
          lines={equity}
          format={wholeDollars}
          height={360}
          log={log}
          logo
        />
      </section>

      <section>
        <h2>Fall from peak</h2>
        <TimeChart
          label="Fall from the highest value so far"
          dates={series.dates}
          lines={drawdown}
          format={wholePercent}
          height={180}
          fill
        />
      </section>

      <div className="split">
        <section>
          <h2>Performance</h2>
          <Performance report={report} />
        </section>
        <section>
          <h2>Where the return came from</h2>
          {report.attribution ? (
            <Factors attribution={report.attribution} />
          ) : (
            <p className="note">
              Needs at least six months of returns that overlap with the factor data. Run{" "}
              <code>make data TICKERS="SPY"</code> to download or refresh it.
            </p>
          )}
        </section>
      </div>

      <section>
        <h2>Monthly returns, %</h2>
        <MonthlyReturns years={report.years} benchmark={benchmark?.ticker ?? null} />
      </section>

      <div className="split">
        <section>
          <h2>Profit by ticker</h2>
          <div className="scroll tall">
            <table>
              <thead>
                <tr>
                  <th scope="col">Ticker</th>
                  <th scope="col" className="number">
                    Profit
                  </th>
                  <th scope="col" className="number">
                    Days held
                  </th>
                  <th scope="col" className="number">
                    Average size
                  </th>
                </tr>
              </thead>
              <tbody>
                {report.contributions.map((row) => (
                  <tr key={row.ticker}>
                    <th scope="row">{row.ticker}</th>
                    <td className="number">{dollars(row.profit)}</td>
                    <td className="number">{percent(row.held, 0)}</td>
                    <td className="number">{percent(row.weight)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
        <section>
          <h2>Trading</h2>
          <dl className="facts">
            <Fact name="Trades" value={activity.trades.toLocaleString("en-US")} />
            <Fact name="Turnover a year" value={percent(activity.turnover, 0)} />
            <Fact name="Average exposure" value={percent(activity.exposure, 0)} />
            <Fact
              name="Winning positions"
              value={
                activity.win_rate === null
                  ? "None closed"
                  : `${percent(activity.win_rate, 0)} of ${activity.closed_positions.toLocaleString("en-US")}`
              }
            />
            <Fact name="Trading costs" value={dollars(activity.costs)} />
            <Fact name="Borrowing costs" value={dollars(activity.financing)} />
          </dl>
          <p className="note">
            Orders fill at the {settings.delay === 1 ? "next" : `${settings.delay}th`}{" "}
            {settings.fill_at}. Each trade pays half of a {settings.costs.spread_bps} bp spread plus{" "}
            {settings.costs.slippage_bps} bp of slippage.
          </p>
        </section>
      </div>

      {Object.keys(report.open_orders).length > 0 && (
        <section>
          <h2>Orders waiting when the data ended</h2>
          <dl className="facts">
            {Object.entries(report.open_orders).map(([ticker, order]) => (
              <Fact key={ticker} name={ticker} value={order} />
            ))}
          </dl>
        </section>
      )}

      <section>
        <div className="section-head">
          <h2>Latest trades</h2>
          {tradesHref && (
            <a href={tradesHref} download={`${report.name}-trades.csv`}>
              Download all {activity.trades.toLocaleString("en-US")} as CSV
            </a>
          )}
        </div>
        <Trades report={report} />
      </section>

      {report.source && (
        <details>
          <summary>Strategy code</summary>
          <pre>{report.source}</pre>
        </details>
      )}
    </>
  );
}

export function toLines(report: Report, ours: number[], theirs: number[] | undefined): Line[] {
  const lines: Line[] = [{ name: report.name, values: ours, emphasis: true }];
  if (report.benchmark && theirs) {
    lines.push({ name: report.benchmark.ticker, values: theirs, emphasis: false });
  }
  return lines;
}

function Performance({ report }: { report: Report }) {
  const { metrics, benchmark } = report;
  const rows: [string, (m: Metrics) => string][] = [
    ["Total return", (m) => percent(m.total_return)],
    ["Return a year", (m) => percent(m.annual_return)],
    ["Volatility", (m) => percent(m.volatility)],
    ["Sharpe ratio", (m) => decimal(m.sharpe)],
    ["Sortino ratio", (m) => decimal(m.sortino)],
    ["Worst fall", (m) => percent(m.max_drawdown.depth)],
    ["Calmar ratio", (m) => decimal(m.calmar)],
  ];
  const { peak, trough, recovered } = metrics.max_drawdown;
  return (
    <>
      <table>
        <thead>
          <tr>
            <th scope="col">
              <span className="sr-only">Metric</span>
            </th>
            <th scope="col" className="number">
              {report.source ? "Strategy" : "Portfolio"}
            </th>
            {benchmark && (
              <th scope="col" className="number">
                {benchmark.ticker}
              </th>
            )}
          </tr>
        </thead>
        <tbody>
          {rows.map(([name, value]) => (
            <tr key={name}>
              <th scope="row">{name}</th>
              <td className="number">{value(metrics)}</td>
              {benchmark && <td className="number quiet">{value(benchmark.metrics)}</td>}
            </tr>
          ))}
          {benchmark && (
            <>
              <tr>
                <th scope="row">Beta to {benchmark.ticker}</th>
                <td className="number">{decimal(benchmark.beta)}</td>
                <td />
              </tr>
              <tr>
                <th scope="row">Correlation with {benchmark.ticker}</th>
                <td className="number">{decimal(benchmark.correlation)}</td>
                <td />
              </tr>
            </>
          )}
        </tbody>
      </table>
      {metrics.max_drawdown.depth < 0 && (
        <p className="note">
          The worst fall ran from {day(peak)} to {day(trough)} and{" "}
          {recovered ? `was recovered by ${day(recovered)}` : "hasn't been recovered"}.
        </p>
      )}
    </>
  );
}

function Trades({ report }: { report: Report }) {
  if (report.recent_trades.length === 0) {
    return <p className="note">No trades were made.</p>;
  }
  return (
    <div className="scroll tall">
      <table>
        <thead>
          <tr>
            <th scope="col">Date</th>
            <th scope="col">Ticker</th>
            <th scope="col" className="number">
              Shares
            </th>
            <th scope="col" className="number">
              Price
            </th>
            <th scope="col" className="number">
              Value
            </th>
            <th scope="col" className="number">
              Cost
            </th>
          </tr>
        </thead>
        <tbody>
          {report.recent_trades.map((trade) => (
            <tr key={`${trade.date}-${trade.ticker}-${trade.reason}`}>
              <td>{day(trade.date)}</td>
              <td>
                {trade.ticker}
                {trade.reason === "delisted" && <span className="quiet"> (delisted)</span>}
              </td>
              <td className="number">{shares(trade.shares)}</td>
              <td className="number">{dollars(trade.price, 2)}</td>
              <td className="number">{dollars(trade.shares * trade.price)}</td>
              <td className="number">{dollars(trade.cost, 2)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Fact({ name, value }: { name: string; value: string }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>{value}</dd>
    </div>
  );
}
