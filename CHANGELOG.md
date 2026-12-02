# Changelog

What was added in each phase, newest first. The reasons behind major choices are in
[docs/decisions](docs/decisions).

## Progress

| Phase | Scope | Status |
|---|---|---|
| 1 | Project skeleton | Done, 2026-12-02 |
| 2 | Data layer: prices, SEC fundamentals, local cache | Done, 2026-12-02 |
| 3 | Backtester core | Done, 2026-12-02 |
| 4 | Strategy report and speed benchmarks | Done, 2026-12-02 |
| 5 | Web UI for backtesting | Not started |
| 6 | Validation tools | Not started |
| 7 | Forward testing and paper portfolios | Not started |
| 8 | Company report v1: valuation and business breakdown | Not started |
| 9 | Filing analysis | Not started |
| 10 | Sentiment | Not started |
| 11 | Investibility score, and a backtest of it | Not started |
| 12 | Sector reports and export | Not started |
| 13 | AI context section (optional) | Not started |
| 14 | Polish and research write-ups | Not started |

## Phase 4: Strategy report and speed benchmarks (2026-12-02)

Every backtest now saves a full report that you can read in the web app. Backtests still start
from the command line; running them in the browser is Phase 5.

### Added

**Reports**
- Metrics for the strategy and SPY: return, volatility, Sharpe, Sortino, Calmar and worst fall,
  plus beta and correlation.
- Factor attribution: how much of the return comes from the market, size, value,
  profitability, investment and momentum, and how much is left over (alpha). The data is the
  free Ken French library, downloaded by `make data`.
- Profit by ticker, win rate, turnover, exposure and costs.
- Reports are saved in `storage/reports/` with a CSV of every trade. `--no-save` skips this.

**Web app**
- A Backtests page listing saved reports.
- A report page with zoomable account value (linear or log) and drawdown charts, a monthly
  returns heatmap, factor loadings with their uncertainty, trades and the strategy's code.

**Speed benchmark**
- `make benchmark` runs the same strategies in Tearsheet and backtrader. Tearsheet was 3x
  faster on one stock, 127x on 50 and 270x on 500. The README has the timings.

### Checked
- backtrader, an independent engine, gives the same account value every day to about 15 digits
  in all three benchmark strategies. Splits, dividends and shorts aren't part of that comparison.
- The factor regression matches the statsmodels library.
- Each ticker's profit, less borrowing costs, adds up exactly to the change in account value.
- The report page was opened in Chrome, including hovering, the log scale and a phone-sized
  window.

### Fixed after first use
- Chrome showed "400 Bad Request" when other projects on `localhost` had left a lot of cookies.
  The web server now accepts much larger requests and ignores cookies.

### Fixed in a bug hunt
This covered Phases 2 to 4, using about 50 large companies and 400 randomly generated markets.
- **Crash:** `make backtest STRATEGY=earnings_yield` failed without a start date, because it began
  before SPY's prices did. Backtests now wait until the financials they need have been reported.
  A benchmark that doesn't cover the whole period is left out, with a warning.
- **Out-of-date prices:** a stock updated a few days before the others was treated as delisted
  and sold. Backtests now stop on the last day all of them have prices, and say so. This
  applies to gaps of up to 14 days.
- **Wrong share counts,** and so wrong market caps, from three causes: typing errors in filings
  (such as Oracle and AMD), splits counted twice (Netflix and Nike), and spin-offs recorded as
  splits (Abbott and Honeywell). Counts are now checked against each other, and left blank if
  they disagree.
- **Missing financials:** added tags for net income (such as Target and AbbVie) and for the revenue
  of banks, utilities and real estate companies.
- **Profit by ticker** could fail to add up when a day had an opening price but no close. The
  data layer already blocks such days, so saved reports weren't affected by this one.

Reports that use market cap or financials should be run again, as their results may change.

Still incomplete: revenue is missing on 41% of days checked for Wells Fargo and 14% for Goldman
Sachs. Visa has no usable share count, and Berkshire Hathaway's B shares rarely do. Honeywell's
market cap may be wrong for a few weeks around its June 2026 spin-off and reverse split.

### Tests
- 269 backend tests, up from 237, and 11 frontend tests, up from 3.

## Phase 3: Backtester core (2026-12-02)

You can write a strategy in Python and backtest it from the command line. Results are printed
as text. Charts, full metrics and the browser editor come in Phases 4 and 5.

### Added

**Engine** (`backend/src/tearsheet/engine/`)
- Two strategy styles: `Strategy` decides bar by bar, and `SignalStrategy` returns all its
  target weights at once. Both share the same compiled accounting code.
- Look-ahead protection. Orders always fill on a later bar, bar-by-bar strategies only
  receive past data, and signal strategies are re-run on shortened data to catch leaks.
- Costs: spread, slippage, market impact, commissions and borrowing.
- Splits, dividends, short positions, a leverage limit, missing prices and delistings.
- Daily, weekly and monthly schedules.
- Strategies run in a separate process with a time limit, a memory cap and no access to
  environment variables such as API keys.

**Command line**
- `tearsheet backtest FILE` prints return, worst drop, trades, costs and a comparison with SPY.

**Examples** (`strategies/`)
- A trend rule on SPY, sector ETF momentum, and a value strategy using SEC financials.

### Checked
- The engine's SPY buy-and-hold from 2005 returned 824.6%, against 824.0% for the total return
  index. The small gap comes from when dividends are reinvested.
- Twelve bugs were added on purpose across Phases 2 and 3. The tests caught 11. The twelfth, a
  split and dividend on the same day, now has a test that catches it.
- Ten years of daily rebalancing across 500 made-up stocks took about 0.13 seconds on the
  development Mac, excluding process startup and loading. The proper benchmark against
  another engine is in Phase 4.

## Phase 2: Data layer (2026-12-02)

Prices and company financials are downloaded once and stored locally. Financials can be
looked up as they were known on any past date.

### Added

**Prices**
- Daily prices, dividends and splits from Yahoo Finance, converted to the prices that actually
  traded. The source can be swapped without touching other code.
- Safeguards: today's unfinished bar is dropped, and a download that has lost history is
  refused.

**Financials**
- An SEC EDGAR client that stays under the SEC's rate limit and retries temporary failures.
- 24 items, such as revenue, net income and total assets, mapped from the different tags
  companies use.
- Point-in-time lookups: a report counts from the day after it was filed, and restated numbers
  only replace the originals once published.
- Share counts and market cap that stay correct through stock splits.

**Command line**
- `tearsheet data update TICKERS`, `tearsheet data status` and
  `tearsheet financials TICKER --as-of DATE`.
- `make data`, `make backtest` and `make coverage` shortcuts.

### Checked
- Total returns for SPY, Apple and Coca-Cola since 2000 match Yahoo's own adjusted prices to
  within 0.003%.
- Apple's market cap on 6 June 2014 comes out at $556 billion, and doesn't jump at its 2014 or
  2020 splits.

- Ticker lookup and financials for 15 large companies on the live SEC site.

### Fixed after the first live run
- Exxon reorganised in July 2026 and got a new SEC company number, so its ticker led to only
  four months of filings and backtests silently skipped it. Filing histories are now joined
  for seven companies that changed number, including Alphabet, Disney and Broadcom.
- Downloads now warn when a company's filings start suspiciously late, and backtests warn when
  a stock is missing financials on more than 10% of its trading days.

### Tests for Phases 2 and 3
- 237 backend tests in total, up from 12, covering 94% of the code. Most of the rest runs in
  the separate strategy process, where coverage isn't measured but the tests do exercise it.

## Phase 1: Project skeleton (2026-12-02)

The app starts, the frontend talks to the backend, and automated checks are in place.
There are no finance features yet.

### Added

**Backend** (`backend/`)
- A FastAPI app with one endpoint, `/api/health`. It reports the version and whether the
  storage folder is writable. Interactive API docs are at `/api/docs`.
- Settings read from `TEARSHEET_*` environment variables (`config.py`).
- Empty `data`, `engine`, `analytics` and `research` modules, ready for later phases.

**Frontend** (`frontend/`)
- A dark home page in React and TypeScript, with a sidebar and a list of planned features.
  Links to unbuilt features are greyed out.
- A connection status that checks the backend every 15 seconds.

**Tests and checks**
- 12 backend tests. Two cover the health check. Ten cover the rule that the engine cannot
  directly import the data layer or common networking libraries, including tests of the
  checker itself.
- 3 frontend tests covering the connected, storage problem and offline states.
- Linting for both sides, plus formatting and strict type checks for Python and type checks
  for TypeScript.
- A GitHub Actions workflow that runs all of these and starts the Docker app.

**Running it**
- Docker setup: `docker compose up --build` serves the app at `http://localhost:8080`,
  reachable only from the same computer.
- `Makefile` shortcuts: `make setup`, `make api`, `make web`, `make check` and `make up`.
- `.env.example`, a template for private settings. The real `.env` is ignored by git.

**Docs and folders**
- `README.md`, this changelog and the first decision record,
  `docs/decisions/0001-architecture.md`.
- Placeholder folders: `strategies/`, `benchmarks/` and `storage/` (local data, ignored by
  git).
