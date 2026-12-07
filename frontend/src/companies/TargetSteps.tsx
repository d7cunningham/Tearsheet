import type { Company, Rating } from "../api";
import { dollars, percent, signedPercent } from "../format";
import { toneOf } from "../parts";

/** What each method means, in plain words. The method's own detail gives its figures. */
const PLAIN: [string, string][] = [
  ["Its usual", "Investors go back towards what they have usually paid for this company."],
  ["Cash flow model", "The cash the business should make in future, valued today and grown a year. Bear to bull case at right."],
  ["Similar companies", "Priced like the comparable companies listed at the bottom of this tab."],
  ["Wall Street analysts", "Where analysts expect the price to be in a year."],
  ["News sentiment", "The price expected anyway, moved up or down by recent headlines."],
];

const plain = (name: string) => PLAIN.find(([start]) => name.startsWith(start))?.[1] ?? "";

interface Row {
  name: string;
  what: string;
  detail: string;
  weight: number | null;
  value: number;
  low: number;
  high: number;
}

/** How the price target is set, step by step: the estimates, their average, then the target. */
export function TargetSteps({ company, rating }: { company: Company; rating: Rating }) {
  const { price, dividend_yield } = company.snapshot;
  const ahead = 1 + rating.cost_of_equity - dividend_yield;
  const unchanged = price * ahead;
  const rows = estimates(company, rating, ahead);
  const all = [price, rating.fair_value, ...rows.map((row) => row.value)];
  const bottom = Math.min(...all) * 0.9;
  const top = Math.max(...all) * 1.04;
  const at = (value: number) => `${((value - bottom) / (top - bottom)) * 100}%`;
  // Near an edge, the label of today's price sits on one side of its line, so it stays inside the chart.
  const place = (price - bottom) / (top - bottom);
  const edge = place > 0.75 ? "end" : place < 0.25 ? "start" : "";
  const fair: Row = {
    name: "Fair value",
    what: "The estimates averaged by their weights: what a share should be worth in a year.",
    detail: "",
    weight: null,
    value: rating.fair_value,
    low: rating.fair_value,
    high: rating.fair_value,
  };

  const capital = company.valuation.reason === null ? company.valuation.capital : null;
  const required = capital
    ? `${percent(rating.cost_of_equity, 1)} a year investors require (${percent(capital.risk_free, 1)} Treasury yield ` +
      `+ beta of ${capital.beta.toFixed(2)} × ${percent(capital.equity_premium, 1)})`
    : `${percent(rating.cost_of_equity, 1)} a year investors require`;

  return (
    <section className="target-steps">
      <h2>Price target</h2>
      <p className="finding">
        Several methods each estimate what a share will be worth in a year, and their weighted average is the fair value.
        Prices rarely get all the way there within a year, so the target assumes the price closes half of the gap.
      </p>

      <div className="ranges estimates">
        <div className="ranges-row heading">
          <h3>1. What each method says a share is worth in a year</h3>
          <div className="ranges-track" aria-hidden="true">
            <span className={`price-mark ${edge}`} style={{ left: at(price) }}>
              Today {dollars(price, 2)}
            </span>
          </div>
          <div className="number" aria-hidden="true">
            Weight
          </div>
          <div className="number" aria-hidden="true">
            In a year
          </div>
        </div>
        {[...rows, fair].map((row) => (
          <div key={row.name} className={`ranges-row${row.weight === null ? " total" : ""}`}>
            <div>
              {row.name}
              <span className="hint">
                {row.what}
                {row.detail && <span className="detail"> {row.detail}.</span>}
              </span>
            </div>
            <div className={`ranges-track ${toneOf(row.value / price - 1)}`} aria-hidden="true">
              <span className="price-line" style={{ left: at(price) }} />
              <span className="ranges-middle" style={{ left: at(row.value) }} />
            </div>
            <div className="number">{row.weight === null ? "100%" : percent(row.weight, 0)}</div>
            <div className="number">
              <strong>{dollars(row.value)}</strong>
              <span className={toneOf(row.value / price - 1, 0)}> {signedPercent(row.value / price - 1, 0)}</span>
              {row.high > row.low && (
                <span className="hint">
                  {dollars(row.low)} to {dollars(row.high)}
                </span>
              )}
            </div>
          </div>
        ))}
      </div>
      {rating.wide && <p className="note">The estimates are far apart here, so the target says less than usual.</p>}
      {company.valuation.reason === null && !rows.some((row) => row.name === "Cash flow model") && (
        <p className="note">
          The cash flow model is left out, as it gives a value below zero with the assumptions below.
        </p>
      )}

      <h3>2. From fair value to the target</h3>
      <ol className="steps" aria-label="From today's price to the target">
        <li>
          <span>Today</span>
          <strong>{dollars(price, 2)}</strong>
        </li>
        <li>
          <span>If nothing changes</span>
          <strong>{dollars(unchanged)}</strong>
        </li>
        <li>
          <span>Fair value</span>
          <strong>{dollars(rating.fair_value)}</strong>
        </li>
        <li className={toneOf(rating.upside, 0)}>
          <span>12-month target</span>
          <strong>{dollars(rating.target)}</strong>
        </li>
      </ol>
      <p className="note wide">
        <strong>If nothing changes:</strong> today's price grown by the {required}
        {dividend_yield > 0 ? `, less ${percent(dividend_yield, 1)} paid as dividends` : ""}. Estimates made for today are
        grown the same way. <strong>Target:</strong> halfway from there to fair
        value, {dollars(unchanged)} + ½ × ({dollars(rating.fair_value)} − {dollars(unchanged)}) = {dollars(rating.target)}.
      </p>
    </section>
  );
}

function estimates({ valuation, street }: Company, rating: Rating, ahead: number): Row[] {
  const scenario = (name: string) =>
    valuation.reason === null ? (valuation.scenarios.find((s) => s.name === name)?.per_share ?? 0) : 0;
  return rating.methods.map(({ name, detail, weight, value }) => {
    let [low, high] = [value, value];
    // Only two methods have a real range: the cash flow cases, and the spread of analysts' targets.
    if (name === "Cash flow model" && scenario("bear") > 0) [low, high] = [scenario("bear") * ahead, scenario("bull") * ahead];
    if (name === "Wall Street analysts" && street?.target_low != null && street.target_high != null)
      [low, high] = [street.target_low, street.target_high];
    return { name, what: plain(name), detail, weight, value, low: Math.min(low, value), high: Math.max(high, value) };
  });
}
