import { Link } from "react-router";

import { Glyph } from "./Glyph";

import { TickerForm } from "./companies/TickerForm";

/** Facts from the README, each checked by a test or a benchmark. */
// Report times were measured on new companies with live data: 24 to 30 seconds.
const FACTS = [
  ["< 1 min", "for a full research report on any US company"],
  ["Up to 5", "valuation methods behind each price target, with every step shown"],
  ["270×", "faster backtests than backtrader, on 500 stocks"],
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
