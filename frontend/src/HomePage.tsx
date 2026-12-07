import { Link } from "react-router";

import { TickerForm } from "./companies/TickerForm";

/** Facts from the README, each checked by a test or a benchmark. */
const FACTS = [
  ["15 digits", "agreement with backtrader on the account value"],
  ["270×", "faster than backtrader on 500 stocks"],
  ["2,000", "resampled histories checked for every backtest"],
] as const;

/** The two things this app does. Past work is on each tool's own page. */
export function HomePage() {
  return (
    <div className="home">
      <header className="home-intro">
        <div>
          <h1>Test a trading idea. Research a company.</h1>
          <p className="lede">Two tools on the same point-in-time data, free and on your own computer.</p>
          <p className="more">
            <Link to="/guide">How it works →</Link>
          </p>
        </div>
        <dl className="facts-strip">
          {FACTS.map(([value, label]) => (
            <div key={label}>
              <dt>{value}</dt>
              <dd>{label}</dd>
            </div>
          ))}
        </dl>
      </header>
      <div className="split tools">
        <section className="tool backtester">
          <Glyph kind="code" />
          <p className="eyebrow">Quant</p>
          <h2>Algorithm backtester</h2>
          <p className="lede">Write a strategy in Python and run it on decades of real prices.</p>
          <ul className="features">
            <li>Realistic costs, and orders that only see the past</li>
            <li>Checked for luck and overfitting</li>
            <li>One test on data it has never seen, then paper trading from today</li>
          </ul>
          <p className="actions">
            <Link className="button primary" to="/backtester">
              Open the backtester
            </Link>
          </p>
        </section>
        <section className="tool research">
          <Glyph kind="report" />
          <p className="eyebrow">Fundamental</p>
          <h2>Equity research report</h2>
          <p className="lede">A sell-side style note on any US-listed company, in about a minute.</p>
          <ul className="features">
            <li>A rating and a 12-month price target, with the reasons</li>
            <li>A cash flow model, similar companies and what Wall Street says</li>
            <li>Filings, insider trades and news, with an Excel export</li>
          </ul>
          <div className="actions">
            <TickerForm />
          </div>
        </section>
      </div>
    </div>
  );
}

/** A large faint drawing in the corner of each tool. */
function Glyph({ kind }: { kind: "code" | "report" }) {
  return (
    <svg className="glyph" viewBox="0 0 120 120" aria-hidden="true">
      {kind === "code" ? (
        <>
          <path d="M38 30L10 60l28 30M82 30l28 30-28 30" />
          <path className="rise" d="M40 76l12-12 10 8 18-22" />
        </>
      ) : (
        <>
          <rect x="24" y="14" width="72" height="92" rx="4" />
          <path d="M38 36h44M38 50h44M38 64h26" />
          <path className="rise" d="M38 92l12-10 10 6 22-18" />
        </>
      )}
    </svg>
  );
}
