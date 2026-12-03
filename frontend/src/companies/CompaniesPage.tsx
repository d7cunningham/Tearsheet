import { type FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router";

import { buildCompany, fetchCompanies } from "../api";
import { day, dollars, money, signedPercent, times } from "../format";
import { JobStatus } from "../JobStatus";
import { useJob } from "../useJob";
import { useLoad } from "../useLoad";

export function CompaniesPage() {
  const state = useLoad(fetchCompanies);
  const navigate = useNavigate();
  const run = useJob();
  const [ticker, setTicker] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    void run.start(
      () => buildCompany(ticker),
      (job) => navigate(`/companies/${job.result.ticker ?? ticker}`),
    );
  }

  return (
    <>
      <h1>Company reports</h1>
      <p className="lede">Valuation, business and filings of any US company, built from what it filed with the SEC.</p>
      <form className="form inline" onSubmit={submit}>
        <label className="narrow">
          Ticker
          <input
            value={ticker}
            onChange={(e) => setTicker(e.target.value.toUpperCase())}
            placeholder="AAPL"
            required
            autoComplete="off"
          />
        </label>
        <button type="submit" className="button primary" disabled={run.busy}>
          Create report
        </button>
      </form>
      <p className="note">The first report takes a minute or two, because it also downloads similar companies.</p>
      <JobStatus run={run} />
      {state.kind === "failed" && <p className="note">Can't load reports. Check that the backend is running.</p>}
      {state.kind === "ready" && state.data.length > 0 && (
        <div className="scroll">
          <table className="reports">
            <thead>
              <tr>
                <th scope="col">Company</th>
                <th scope="col">Sector</th>
                {["Price", "Past year", "Market value", "P/E", "Base case", "Earnings flags"].map((name) => (
                  <th key={name} scope="col" className="number">
                    {name}
                  </th>
                ))}
                <th scope="col">Updated</th>
              </tr>
            </thead>
            <tbody>
              {state.data.map((row) => (
                <tr key={row.ticker}>
                  <th scope="row">
                    <Link to={`/companies/${row.ticker}`}>{row.ticker}</Link> <span className="quiet">{row.name}</span>
                  </th>
                  <td>{row.sector}</td>
                  <td className="number">{dollars(row.price, 2)}</td>
                  <td className="number">{signedPercent(row.return_year)}</td>
                  <td className="number">{money(row.market_cap)}</td>
                  <td className="number">{times(row.pe)}</td>
                  <td className="number">{row.value === null ? "–" : dollars(row.value)}</td>
                  <td className="number">{row.flags}</td>
                  <td>{day(row.created)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
