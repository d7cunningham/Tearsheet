import { useMemo } from "react";
import { Link } from "react-router";

import type { Company } from "../api";
import { day, dollars, money, percent, times } from "../format";
import { Fact, Warnings } from "../parts";
import { type Line, TimeChart } from "../report/TimeChart";
import type { TabProps } from "./CompanyPage";
import { Outdated } from "./Outdated";
import { Components, describeRating } from "./Rating";
import { Tone } from "./Street";
import { ValueRanges } from "./ValueRanges";

export const growth = (value: number) => `${value < 100 ? "−" : "+"}${Math.abs(value - 100).toFixed(1)}%`;

/** The company and the market, both starting at 100. */
export const returnLines = ({ ticker, prices }: Company): Line[] => [
  { name: ticker, values: prices.company, emphasis: true },
  { name: "SPY", values: prices.market, emphasis: false },
];

/** The first page of the note: the rating, the reasons for it and the main figures. */
export function Report({ company, rebuild, busy }: TabProps) {
  const { snapshot, prices, filings, rating, sentiment, ticker } = company;
  const { multiples } = snapshot;
  const lines = useMemo(() => returnLines(company), [company]);
  const flags = filings.quality.filter((check) => check.status === "flag");

  return (
    <>
      {rating === null && <Outdated part="rating" rebuild={rebuild} busy={busy} />}
      {rating !== null && rating.reason !== null && (
        <section>
          <h2>Not rated</h2>
          <p className="note">{rating.reason}</p>
        </section>
      )}
      {rating?.reason === null && (
        <div className="split">
          <section>
            <h2>Summary</h2>
            <p className="finding">{describeRating(company, rating)}</p>
            {rating.wide && (
              <p className="finding">
                The estimates behind the target are far apart, from {dollars(rating.low)} to {dollars(rating.high)}, so it
                says less than usual.
              </p>
            )}
            <Reasons explanation={company.explanation} />
            <Points title="Strengths" items={rating.strengths} />
            <Points title="Weaknesses" items={rating.weaknesses} />
          </section>
          <section>
            <h2>Rating components</h2>
            <Components rating={rating} />
          </section>
        </div>
      )}

      <div className="split">
        <section>
          <h2>Total return</h2>
          <TimeChart
            label="Total return with dividends"
            dates={prices.dates}
            lines={lines}
            format={growth}
            height={300}
            logo
          />
        </section>
        <section>
          <h2>Estimates of value</h2>
          <ValueRanges company={company} />
          <p className="note">
            The <Link to={`/research/${ticker}/valuation`}>Valuation tab</Link> has every assumption.
          </p>
        </section>
      </div>

      <div className="split">
        <section>
          <h2>News sentiment</h2>
          {sentiment === null ? (
            <p className="note">Refresh the report to get it.</p>
          ) : sentiment.reason !== null ? (
            <p className="note">{sentiment.reason}</p>
          ) : (
            <>
              <Tone sentiment={sentiment} />
              <p className="finding">{sentiment.summary}</p>
              <p className="note">
                Written by AI from headlines. The{" "}
                <Link to={`/research/${ticker}/street`}>Street and sentiment tab</Link> has each one.
              </p>
            </>
          )}
          <h3>Earnings quality</h3>
          <p className="finding">
            {flags.length === 0
              ? "None of the checks found a reason for concern."
              : `Flagged: ${flags.map((check) => check.name.toLowerCase()).join(", ")}. The Filings tab has the details.`}
          </p>
        </section>
        <section>
          <h2>Key figures</h2>
          <div className="pair">
            <dl className="facts">
              <Fact name="Market value" value={money(multiples.market_cap)} />
              <Fact name="Enterprise value" value={money(multiples.enterprise_value)} />
              <Fact name="Cash and securities" value={money(snapshot.cash)} />
              <Fact name="Debt" value={money(snapshot.debt)} />
              <Fact name="52-week range" value={`${dollars(snapshot.low, 2)} to ${dollars(snapshot.high, 2)}`} />
              <Fact name="Dividend yield" value={percent(snapshot.dividend_yield, 2)} />
            </dl>
            <dl className="facts">
              <Fact name="P/E" value={times(multiples.pe)} />
              <Fact name="EV/EBITDA" value={times(multiples.ev_ebitda)} />
              <Fact name="P/S" value={times(multiples.ps)} />
              <Fact name="P/B" value={times(multiples.pb)} />
              <Fact name="Free cash flow yield" value={percent(multiples.fcf_yield)} />
              <Fact name="Operating margin" value={percent(multiples.operating_margin)} />
            </dl>
          </div>
          <p className="note">
            Figures cover the twelve months to {day(snapshot.period_end)}. Debt leaves out leases. A dash means that the
            filings don't give the figure, or that it would be negative.
          </p>
        </section>
      </div>
      <Warnings items={company.warnings} />
    </>
  );
}

/** Why the rating and the target are what they are, in the words of a model. */
function Reasons({ explanation }: { explanation: Company["explanation"] }) {
  if (!explanation) return null;
  if (explanation.reason !== null) return <p className="note">There are no written reasons. {explanation.reason}</p>;
  const { rating, valuation } = explanation;
  return (
    <>
      {rating.length > 0 && (
        <>
          <h3>Reasons for the rating</h3>
          <p className="finding">{rating.join(" ")}</p>
        </>
      )}
      {valuation.length > 0 && (
        <>
          <h3>Reasons for the price target</h3>
          <p className="finding">{valuation.join(" ")}</p>
        </>
      )}
      <p className="note">Written by AI from the figures in this report, and checked against them.</p>
    </>
  );
}

function Points({ title, items }: { title: string; items: string[] }) {
  return (
    <>
      <h3>{title}</h3>
      {items.length === 0 ? (
        <p className="quiet">No measure stands out.</p>
      ) : (
        <ul className="points">
          {items.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      )}
    </>
  );
}
