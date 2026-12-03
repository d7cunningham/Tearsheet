import type { Company, FiscalYear } from "../api";
import { day, money, percent, signedPercent } from "../format";
import { Measures } from "./Rating";

const year = (iso: string) => iso.slice(0, 4);

const AXES = { segment: "Revenue by segment", product: "Revenue by product", region: "Revenue by region" };

type Row = [string, (y: FiscalYear) => string];

const HISTORY: Row[] = [
  ["Revenue", (y) => money(y.revenue)],
  ["Gross margin", (y) => percent(y.gross_margin)],
  ["Operating margin", (y) => percent(y.operating_margin)],
  ["Net margin", (y) => percent(y.net_margin)],
  ["Net income", (y) => money(y.net_income)],
  ["Free cash flow", (y) => money(y.free_cash_flow)],
  ["Free cash flow / net income", (y) => percent(y.cash_conversion, 0)],
  ["Return on equity", (y) => percent(y.return_on_equity)],
];

const SPENDING: Row[] = [
  ["Operating cash flow", (y) => money(y.operating_cash_flow)],
  ["Capital expenditure", (y) => money(y.capex)],
  ["Research and development", (y) => money(y.research)],
  ["Acquisitions", (y) => money(y.acquisitions)],
  ["Buybacks", (y) => money(y.buybacks)],
  ["Dividends", (y) => money(y.dividends)],
];

export function Financials({ company }: { company: Company }) {
  const { years, breakdowns } = company.business;
  return (
    <>
      <section>
        <h2>Ten-year record</h2>
        <div className="columns-grid">
          <Columns title="Revenue" years={years} value={(y) => y.revenue} format={money} />
          <Columns title="Operating margin" years={years} value={(y) => y.operating_margin} format={percent} />
          <Columns title="Net income" years={years} value={(y) => y.net_income} format={money} />
          <Columns title="Free cash flow" years={years} value={(y) => y.free_cash_flow} format={money} />
        </div>
      </section>
      {breakdowns.map((split) => (
        <section key={split.axis}>
          <h2>{AXES[split.axis]}</h2>
          <Breakdown split={split} />
        </section>
      ))}
      {breakdowns.length === 0 && (
        <section>
          <h2>Revenue breakdown</h2>
          <p className="note">Its annual reports have no breakdown of revenue that adds up to the total.</p>
        </section>
      )}
      <section>
        <h2>Profitability</h2>
        <History years={years} rows={HISTORY} />
      </section>
      <section>
        <h2>Use of cash</h2>
        <History years={years} rows={SPENDING} />
        <p className="note">
          Fiscal years, as filed. The last one ended on {day(years.at(-1)?.end ?? "")}. A dash means the figure wasn't
          reported, which often just means zero.
        </p>
      </section>
      {company.rating?.reason === null && <Measures ticker={company.ticker} rating={company.rating} />}
    </>
  );
}

interface ColumnsProps {
  title: string;
  years: FiscalYear[];
  value: (year: FiscalYear) => number | null;
  format: (value: number | null) => string;
}

/** One figure over the years. The table below it has every value. */
function Columns({ title, years, value, format }: ColumnsProps) {
  const values = years.map(value);
  const known = values.filter((v) => v !== null);
  if (known.length === 0) return null;
  const top = Math.max(0, ...known);
  const bottom = Math.min(0, ...known);
  const span = top - bottom || 1;
  const last = years.at(-1);
  return (
    <figure className="column-chart">
      <figcaption>
        {title} <strong>{format(last ? value(last) : null)}</strong>
      </figcaption>
      <div className="column-plot" role="img" aria-label={`${title} by fiscal year`}>
        {years.map((y, i) => {
          const v = values[i] ?? null;
          return (
            <div key={y.end} className="column-slot">
              {v !== null && (
                <span
                  className={`column ${v < 0 ? "below" : ""}`}
                  style={{
                    bottom: `${((Math.min(v, 0) - bottom) / span) * 100}%`,
                    height: `${(Math.abs(v) / span) * 100}%`,
                  }}
                />
              )}
              <span className="column-tip">
                {year(y.end)} <strong>{format(v)}</strong>
              </span>
            </div>
          );
        })}
      </div>
      <div className="column-axis" aria-hidden="true">
        <span>{year(years[0]?.end ?? "")}</span>
        <span>{year(last?.end ?? "")}</span>
      </div>
    </figure>
  );
}

function Breakdown({ split }: { split: Company["business"]["breakdowns"][number] }) {
  const total = split.totals.at(-1) ?? 0;
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th scope="col">Part</th>
            {split.years.map((end) => (
              <th key={end} scope="col" className="number">
                {year(end)}
              </th>
            ))}
            <th scope="col" className="number">
              Change
            </th>
            <th scope="col" className="share-head">
              Share of revenue
            </th>
          </tr>
        </thead>
        <tbody>
          {split.rows.map((row) => {
            const [before, now] = row.values.slice(-2);
            const share = total > 0 ? Math.max(0, now ?? 0) / total : 0;
            return (
              <tr key={row.name}>
                <th scope="row">{row.name}</th>
                {row.values.map((value, i) => (
                  <td key={split.years[i]} className="number">
                    {money(value)}
                  </td>
                ))}
                <td className="number">{now != null && before != null && before > 0 ? signedPercent(now / before - 1) : "–"}</td>
                <td>
                  <span className="share">
                    <span className="share-track">
                      <span style={{ width: `${Math.min(1, share) * 100}%` }} />
                    </span>
                    {percent(share, 0)}
                  </span>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function History({ years, rows }: { years: FiscalYear[]; rows: Row[] }) {
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th scope="col">Fiscal year</th>
            {years.map((y) => (
              <th key={y.end} scope="col" className="number">
                {year(y.end)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map(([name, value]) => (
            <tr key={name}>
              <th scope="row">{name}</th>
              {years.map((y) => (
                <td key={y.end} className="number">
                  {value(y)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
