import { useMemo } from "react";

import type { Company } from "../api";
import { day, dollars, money, percent, times } from "../format";
import { Fact } from "../report/ReportPage";
import { type Line, TimeChart } from "../report/TimeChart";
import { ValueRanges } from "./ValueRanges";

const growth = (value: number) => `${value < 100 ? "−" : "+"}${Math.abs(value - 100).toFixed(1)}%`;

export function Summary({ company }: { company: Company }) {
  const { snapshot, prices, filings } = company;
  const { multiples } = snapshot;
  const lines = useMemo<Line[]>(
    () => [
      { name: company.ticker, values: prices.company, emphasis: true },
      { name: "SPY", values: prices.market, emphasis: false },
    ],
    [company.ticker, prices],
  );
  const flags = filings.quality.filter((check) => check.status === "flag");

  return (
    <>
      {company.warnings.length > 0 && (
        <section className="warnings" aria-label="Warnings">
          <h2>Warnings</h2>
          <ul>
            {company.warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </section>
      )}
      <section>
        <h2>Total return</h2>
        <TimeChart
          label="Total return with dividends"
          dates={prices.dates}
          lines={lines}
          format={growth}
          height={340}
          logo
        />
      </section>
      <section>
        <h2>Valuation range</h2>
        <ValueRanges company={company} />
        {company.valuation.reason !== null && <p className="note">{company.valuation.reason}</p>}
        <p className="note">
          Each bar is one way to estimate a share's value. They rest on assumptions, so they give a range and not a
          target.
        </p>
      </section>
      <div className="split">
        <section>
          <h2>Price and size</h2>
          <dl className="facts">
            <Fact name="Market value" value={money(multiples.market_cap)} />
            <Fact name="Enterprise value" value={money(multiples.enterprise_value)} />
            <Fact name="Cash and securities" value={money(snapshot.cash)} />
            <Fact name="Debt" value={money(snapshot.debt)} />
            <Fact name="52-week range" value={`${dollars(snapshot.low, 2)} to ${dollars(snapshot.high, 2)}`} />
            <Fact name="Dividend yield" value={percent(snapshot.dividend_yield, 2)} />
          </dl>
        </section>
        <section>
          <h2>Multiples and margins</h2>
          <dl className="facts">
            <Fact name="P/E" value={times(multiples.pe)} />
            <Fact name="EV/EBITDA" value={times(multiples.ev_ebitda)} />
            <Fact name="P/S" value={times(multiples.ps)} />
            <Fact name="P/B" value={times(multiples.pb)} />
            <Fact name="Free cash flow yield" value={percent(multiples.fcf_yield)} />
            <Fact name="Operating margin" value={percent(multiples.operating_margin)} />
          </dl>
        </section>
      </div>
      <p className="note">
        Figures cover the twelve months to {day(snapshot.period_end)}. Debt leaves out leases. A dash means that the
        filings don't give the figure, or that it would be negative.
      </p>
      <section>
        <h2>Earnings quality</h2>
        <p>
          {flags.length === 0
            ? "None of the checks found a reason for concern."
            : `Flagged: ${flags.map((check) => check.name.toLowerCase()).join(", ")}. The Filings tab has the details.`}
        </p>
      </section>
    </>
  );
}
