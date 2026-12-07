import { Link } from "react-router";

/** How both tools work, in plain words. The design notes in the repository go deeper. */
export function GuidePage() {
  return (
    <article className="guide">
      <header className="quote">
        <h1>How Tearsheet works</h1>
        <p className="lede">
          Both tools read the same local data: prices from Yahoo Finance, financials from SEC filings and the S&amp;P
          500's past members from Wikipedia. Everything is free and stays on this computer.
        </p>
        <nav className="guide-index" aria-label="Guide">
          <a href="#backtester">Backtester</a>
          <a href="#validation">Validation</a>
          <a href="#research">Research report</a>
          <a href="#data">Data and limits</a>
        </nav>
      </header>

      <div className="split">
        <section id="backtester">
          <h2>Backtester</h2>
          <h3>Writing a strategy</h3>
          <p>
            A strategy is a Python class. It lists the tickers it may trade (or <code>"sp500"</code> for the index as
            it was on each day), how often it decides, and the financials it reads. Each time it runs, it sees only the
            past and sets target weights. It can use numpy, pandas, SciPy, scikit-learn and CVXPY.
          </p>
          <h3>What a run does</h3>
          <ul className="points">
            <li>An order decided at a close fills at the next day's open.</li>
            <li>Each trade pays half of a 2 bp spread and 1 bp of slippage, unless you change them.</li>
            <li>Dividends are reinvested, idle cash earns the Treasury bill rate, and delisted shares are sold.</li>
            <li>The account is compared with SPY, and with the same tickers held in equal parts.</li>
          </ul>
          <h3>After a backtest</h3>
          <p>
            <strong>Out-of-sample test.</strong> Data from 2025 on is kept away from every backtest. Running the
            finished strategy there once is the closest thing to trading it for real, and every run is recorded.
          </p>
          <p>
            <strong>Forward test.</strong> The strategy is frozen and makes one decision after each close from today,
            in a log that can't be changed without it showing.
          </p>
        </section>

        <section id="validation">
          <h2>Validation</h2>
          <p>Every backtest is checked for luck and overfitting.</p>
          <ul className="points">
            <li>
              <strong>Walk-forward analysis.</strong> Each year, the version that did best over the three years before is
              chosen, then traded on a year it hasn't seen.
            </li>
            <li>
              <strong>Bootstrap.</strong> Daily returns are cut into blocks of about a month and reshuffled into 2,000
              other histories, to show the range of outcomes.
            </li>
            <li>
              <strong>Probabilistic Sharpe ratio.</strong> The confidence that the true Sharpe ratio is above zero,
              shown next to how many versions of the strategy were tried.
            </li>
            <li>
              <strong>Costs.</strong> The same strategy at 0 to 50 bp a trade.
            </li>
          </ul>
          <h3>The verdict</h3>
          <p>
            <strong>Holds up</strong> means a walk-forward Sharpe ratio above zero and at least half the backtest's, and
            at least 95% confidence. <strong>Weak</strong> means a walk-forward Sharpe ratio of zero or less, or under
            80% confidence. Anything between is <strong>Mixed</strong>. It says how far to trust a result, not whether
            to trade it.
          </p>
        </section>
      </div>

      <div className="split">
        <section id="research">
          <h2>Research report</h2>
          <h3>Rating</h3>
          <p>
            Seven components are scored from 0 to 100 against similar companies: valuation (30%), growth, quality
            (15% each), financial health, momentum, analysts and news sentiment (10% each). A score of 60 and up is
            Outperform, and 40 and below is Underperform.
          </p>
          <h3>Price target</h3>
          <p>
            It blends the company's usual multiple, a cash flow model, similar companies' multiples, Wall Street's
            average target and news sentiment, and assumes that half of the gap to that value closes within a year.
          </p>
          <h3>AI</h3>
          <p>
            Claude Haiku labels recent headlines and writes short reasons for the rating. Code checks every sentence
            against the report's figures, and the report works without it.
          </p>
          <h3>What the rating is not</h3>
          <p>
            The rating was rebuilt for the S&amp;P 500 from 2012 to 2024, and it didn't predict returns. Read it as a
            structured summary of a company, not a forecast.
          </p>
        </section>

        <section id="data">
          <h2>Data and limits</h2>
          <ul className="points">
            <li>Daily bars of US stocks and ETFs only.</li>
            <li>
              SEC financials count from the day after they were filed, as first reported. Machine-readable filings
              begin in 2009–2011, so strategies that read financials start there.
            </li>
            <li>
              Free data lacks most companies that were taken over or went bust, so backtests on single stocks lean a
              little towards survivors. Reports say how many companies were left out.
            </li>
            <li>There are no free analyst forecasts, so forward earnings become trailing ones.</li>
            <li>Banks, insurers and property trusts get no cash flow model.</li>
            <li>Strategy code runs in its own process but can read files on this computer. Only run code you trust.</li>
          </ul>
          <p className="note">
            Coming from QuantConnect? The porting guide in the repository maps its calls to these. Open{" "}
            <Link to="/data">Data</Link> to see what is downloaded.
          </p>
        </section>
      </div>
    </article>
  );
}
