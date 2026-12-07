import { useState } from "react";
import { Link } from "react-router";

import { deleteCompany, fetchCompanies } from "../api";
import { DeleteButton } from "../DeleteButton";
import { day, dollars, money, signedPercent, times } from "../format";
import { Headings, toneOf } from "../parts";
import { useLoad } from "../useLoad";
import { RatingBadge } from "./Rating";
import { TickerForm } from "./TickerForm";

const COLUMNS = ["Company", "Rating", "Sector", "Price", "12-month target", "Upside", "Past year", "Market value", "P/E", "Updated", ""];

export function ResearchPage() {
  const state = useLoad(fetchCompanies);
  const [deleted, setDeleted] = useState<string[]>([]);
  const reports = state.kind === "ready" ? state.data.filter((row) => !deleted.includes(row.ticker)) : [];
  return (
    <>
      <section>
        <h1>Equity research</h1>
        <p className="lede">A report on any company that files annual reports with the SEC, in the S&amp;P 500 or not.</p>
        <TickerForm />
      </section>
      <section>
        <h2>Reports</h2>
        {state.kind === "failed" && <p className="note">Can't load reports. Check that the backend is running.</p>}
        {state.kind === "ready" && reports.length === 0 && <p className="note">None yet.</p>}
        {reports.length > 0 && (
          <div className="scroll">
            <table>
              <Headings names={COLUMNS} text={[0, 1, 2]} />
              <tbody>
                {reports.map((row) => (
                  <tr key={row.ticker}>
                    <th scope="row">
                      <Link to={`/research/${row.ticker}`}>{row.ticker}</Link> <span className="quiet">{row.name}</span>
                    </th>
                    <td>
                      <RatingBadge rating={row.rating} />
                    </td>
                    <td className="quiet">{row.sector}</td>
                    <td className="number">{dollars(row.price, 2)}</td>
                    <td className="number">{row.target === null ? "–" : dollars(row.target)}</td>
                    <td className={`number ${toneOf(row.upside, 0)}`}>{signedPercent(row.upside, 0)}</td>
                    <td className={`number ${toneOf(row.return_year)}`}>{signedPercent(row.return_year)}</td>
                    <td className="number">{money(row.market_cap)}</td>
                    <td className="number">{times(row.pe)}</td>
                    <td className="number quiet">{day(row.created)}</td>
                    <td className="number">
                      <DeleteButton
                        name={`report on ${row.ticker}`}
                        onDelete={() => deleteCompany(row.ticker)}
                        onDeleted={() => setDeleted((tickers) => [...tickers, row.ticker])}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
