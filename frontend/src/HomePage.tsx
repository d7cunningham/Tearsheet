import { useCallback, useMemo } from "react";
import { Link } from "react-router";

import { fetchCompanies, fetchCompany, fetchReport, fetchResults } from "./api";
import { RatingBadge } from "./companies/Rating";
import { growth, returnLines } from "./companies/Report";
import { TickerForm } from "./companies/TickerForm";
import { day, decimal, dollars, signedPercent } from "./format";
import { Headings, toneOf } from "./parts";
import { toLines } from "./report/Performance";
import { TimeChart } from "./report/TimeChart";
import { useLoad } from "./useLoad";

const SHOWN = 5;

/** The two things this app does, with what was last done in each. */
export function HomePage() {
  return (
    <div className="split home">
      <Backtester />
      <Research />
    </div>
  );
}

function Backtester() {
  const state = useLoad(fetchResults);
  const results = state.kind === "ready" ? state.data.slice(0, SHOWN) : [];
  return (
    <section>
      <h1>Algorithm backtester</h1>
      <p className="lede">
        Write a trading strategy in Python and run it on years of real prices. Every run is checked for luck and
        overfitting, can be tested on data it has never seen, and can then trade on paper from today.
      </p>
      <p className="actions">
        <Link className="button primary" to="/backtester">
          Open the backtester
        </Link>
      </p>
      {results[0] && (
        <>
          <LatestBacktest key={results[0].id} id={results[0].id} />
          <h2>Latest backtests</h2>
          <div className="scroll">
            <table>
              <Headings names={["Strategy", "Per year", "Sharpe", "Run on"]} />
              <tbody>
                {results.map((row) => (
                  <tr key={row.id}>
                    <th scope="row">
                      <Link to={`/backtests/${row.id}`}>{row.name}</Link>
                    </th>
                    <td className={`number ${toneOf(row.annual_return)}`}>{signedPercent(row.annual_return)}</td>
                    <td className="number">{decimal(row.sharpe)}</td>
                    <td className="number quiet">{day(row.created)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}

const wholeDollars = (value: number) => dollars(value);

function LatestBacktest({ id }: { id: string }) {
  const state = useLoad(useCallback((signal: AbortSignal) => fetchReport(id, signal), [id]));
  const report = state.kind === "ready" ? state.data : null;
  const lines = useMemo(() => report && toLines(report, report.series.equity, report.series.benchmark), [report]);
  if (!report || !lines) return null;
  const { total_return: total } = report.metrics;
  return (
    <>
      <p className="latest">
        <Link to={`/backtests/${id}`}>{report.name}</Link>
        <span className={toneOf(total)}>{signedPercent(total)}</span>
        <span className="quiet">
          {day(report.start)} to {day(report.end)}
        </span>
      </p>
      <TimeChart
        label="Account value of the latest backtest"
        dates={report.series.dates}
        lines={lines}
        format={wholeDollars}
        height={210}
        logo
      />
    </>
  );
}

function LatestReport({ ticker }: { ticker: string }) {
  const state = useLoad(useCallback((signal: AbortSignal) => fetchCompany(ticker, signal), [ticker]));
  const company = state.kind === "ready" ? state.data : null;
  const lines = useMemo(() => company && returnLines(company), [company]);
  if (!company || !lines) return null;
  const { snapshot, prices } = company;
  return (
    <>
      <p className="latest">
        <Link to={`/research/${ticker}`}>{company.name}</Link>
        <span>{dollars(snapshot.price, 2)}</span>
        <span className={toneOf(snapshot.return_year)}>{signedPercent(snapshot.return_year)}</span>
        <span className="quiet">over the past year</span>
      </p>
      <TimeChart
        label="Total return of the latest company"
        dates={prices.dates}
        lines={lines}
        format={growth}
        height={210}
      />
    </>
  );
}

function Research() {
  const state = useLoad(fetchCompanies);
  const reports = state.kind === "ready" ? state.data : [];
  const latest = [...reports].sort((a, b) => b.created.localeCompare(a.created)).slice(0, SHOWN);
  return (
    <section>
      <h1>Equity research report</h1>
      <p className="lede">
        Enter the name or ticker of a US-listed company for a full report: a rating, a 12-month price target, what Wall Street
        says, news sentiment, valuation, financials and filings.
      </p>
      <TickerForm />
      {latest[0] && (
        <>
          <LatestReport key={latest[0].ticker} ticker={latest[0].ticker} />
          <h2>Latest reports</h2>
          <div className="scroll">
            <table>
              <Headings names={["Company", "Rating", "Price", "Target", "Upside"]} text={[0, 1]} />
              <tbody>
                {latest.map((row) => (
                  <tr key={row.ticker}>
                    <th scope="row">
                      <Link to={`/research/${row.ticker}`}>{row.ticker}</Link> <span className="quiet">{row.name}</span>
                    </th>
                    <td>
                      <RatingBadge rating={row.rating} />
                    </td>
                    <td className="number">{dollars(row.price, 2)}</td>
                    <td className="number">{row.target === null ? "–" : dollars(row.target)}</td>
                    <td className={`number ${toneOf(row.upside)}`}>{signedPercent(row.upside, 0)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
