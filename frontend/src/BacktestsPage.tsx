import { Link } from "react-router";

import { fetchReports } from "./api";
import { day, decimal, percent } from "./format";
import { useLoad } from "./useLoad";

export function BacktestsPage() {
  const state = useLoad(fetchReports);
  return (
    <>
      <h1>Backtests</h1>
      {state.kind === "loading" && <p className="lede">Loading…</p>}
      {state.kind === "failed" && (
        <p className="lede">Can't load reports. Check that the backend is running.</p>
      )}
      {state.kind === "ready" && state.data.length === 0 && (
        <div className="lede">
          <p>No reports yet. Run a backtest from the project folder, then reload this page:</p>
          <pre>make backtest STRATEGY=trend_spy</pre>
        </div>
      )}
      {state.kind === "ready" && state.data.length > 0 && (
        <div className="scroll">
          <table className="reports">
            <thead>
              <tr>
                <th scope="col">Strategy</th>
                <th scope="col">Period</th>
                <th scope="col" className="number">
                  Total
                </th>
                <th scope="col" className="number">
                  Per year
                </th>
                <th scope="col" className="number">
                  Sharpe
                </th>
                <th scope="col" className="number">
                  Worst fall
                </th>
                <th scope="col" className="number">
                  Run on
                </th>
              </tr>
            </thead>
            <tbody>
              {state.data.map((report) => (
                <tr key={report.id}>
                  <th scope="row">
                    <Link to={`/backtests/${report.id}`}>{report.name}</Link>
                  </th>
                  <td>
                    {day(report.start)} to {day(report.end)}
                  </td>
                  <td className="number">{percent(report.total_return)}</td>
                  <td className="number">{percent(report.annual_return)}</td>
                  <td className="number">{decimal(report.sharpe)}</td>
                  <td className="number">{percent(report.max_drawdown)}</td>
                  <td className="number quiet">{day(report.created)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
