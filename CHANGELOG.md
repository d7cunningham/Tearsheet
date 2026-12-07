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
| 5 | Web UI for backtesting | Done, 2026-12-02 |
| 6 | Validation tools | Done, 2026-12-02 |
| 7 | Forward testing and paper portfolios | Done, 2026-12-03 |
| 8 | Company report v1: valuation and business breakdown | Done, 2026-12-03 |
| 9 | Filing analysis | Done, 2026-12-03 |
| 10 | Sentiment | Done, 2026-12-03 |
| 11 | Investibility score, and a backtest of it | Done, 2026-12-03 |
| – | Redesign around the two main features | Done, 2026-12-03 |
| 12 | Sector reports and export | Partly done: Excel export of company reports |
| 13 | AI context section (optional) | Done: news sentiment, reasons for the rating and target |
| 14 | Polish and research write-ups | Not started |

## Backtester accuracy check, company search and new colours (2026-12-03)

### Checked
- **The backtester's accounts are right.** A second simulator, written separately in plain Python, gave the same account value on every day for
  25 random portfolios of real shares, with short positions, splits, dividends and costs. The Backtrader library gave the same on
  three more. SPY's yearly returns match the published ones.
- **Every trap that was tested:** look-ahead, costs, cash, large orders, price errors, tickers chosen with hindsight, and how often luck passes the
  Sharpe test. What was wrong is under Fixed.

### Added
- **Search by company name.** "apple", "mcdonald's", "google" and "mircosoft" all work, here and in the top bar. Names come from the SEC's list and are
  updated weekly. A guess at a misspelled name has to be confirmed before a report is made.
- **Trading costs on the Robustness tab:** the same strategy if each trade cost 0 to 50 basis points.
- **Same tickers, held equally:** a second comparison that shows how much of a result comes from the choice of tickers.
- **Warnings** for orders above 5% of a day's volume, and for price moves that look like mistakes in the data.

### Changed
- **The probabilistic Sharpe ratio replaced the deflated one.** It doesn't correct for how many versions were tried, so that number is shown next to it. Older
  backtests need another run to get it.
- **The AI text in reports is about half as long:** two sentences on the rating and two on the target. It reads fewer figures too, so it costs about
  $0.00025 and not $0.0005. The news summary is one sentence.
- **Green and red replaced gold** as the main colours, also in the Excel export. Estimates of value are green above the price and red below.

### Fixed
- **Strategies that peek at the future only on rare days got through.** One that sold before every 7% fall was caught in 1 of 20 tries, and now in all 20.
  This only concerned `SignalStrategy`.
- **Idle cash earned nothing.** It now earns the Treasury bill rate. This made strategies that are often out of the market look worse than they were. Forward tests
  that are already running keep their old rules.

### Not covered
- Companies that went bankrupt and that you don't list are still missing from a backtest.
- Nothing can prove that a strategy doesn't peek, or what real trading would have cost.

## Written reasons and more accurate financials (2026-12-03)

### Added
- **Reasons for the rating and the price target,** written by AI on the Report tab and in the Excel summary. Claude Haiku 5.5 gets only
  the report's own figures. Code then removes any sentence that names a wrong number, gets a direction wrong or sounds like
  advice. It costs about $0.0005 to $0.0015, and nothing if the report hasn't changed. Without an API key the report works as before.
- The Price target table now shows every step from the methods to fair value to the 12-month target.

- **A large simulation of the rating,** with 63,984 past ratings from 2012 to 2024 and 5,000 sets of weights. The rating didn't predict
  returns, and no other weights did reliably better, so nothing was changed. The [note](docs/decisions/0012-rating-simulations.md) has the
  results. Analysts and news have no free history and couldn't be tested.

### Changed
- The app now says that the rating was tested and didn't predict returns. It used to say that it was untested.
- "Its own history" is now called **"Its usual 5-year P/E"** (or P/S). Older reports show the new name too.

### Fixed
- **Revenue was far too low for some years of some companies.** They file the sales of a joint venture under the same tag as the
  total, so General Mills had $2 billion instead of $20 billion. Its cash flow value was 28 times its price.
- **Impairments were added back twice** for companies that report them together with restructuring. This made the cash
  flow value too high.
- A cash flow value below zero is no longer drawn as an estimate of what a share is worth.
- Figures that round to zero are no longer shown as "−0.0%".

Refresh existing reports to get these changes.

## Better cash flow model and Excel export (2026-12-03)

### Added
- **Export to Excel** on every company report, with up to 12 sheets and live formulas. Changing a case or an assumption changes the
  value, the price target and the rating.
- The cash flow model has three new assumptions: growth in year 1, growth in year 2 and the exit multiple.

### Changed
- **The cash flow model was too low and works differently now.** It uses analysts' forecasts for two years, margins before one-off
  charges, mid-year discounting, an exit multiple next to the perpetuity, and a lower equity premium (4.5%, was 5%).
  The [design notes](docs/decisions/0008-company-reports.md) list every change and the reason.
- The return that investors require is lower too, because of the premium. This moves targets and ratings slightly.
- Brighter gold, with a glow on the main buttons.

### Fixed
- Investment that a company reports under an unusual name counted as zero, which made Verizon and NextEra look too valuable.
- One-off charges and the cost of past acquisitions counted as if they came back every year.

### Verified
- Over 118 companies, the middle value went from 72% to 92% of the share price, and those within 30% of it from 37% to 49%.
- An independent program calculated every formula in six exported reports again, and all 2,003 results matched. In the bear,
  base and bull cases, Excel and the app gave the same value.
- **Not verified:** the file in Microsoft Excel itself (only in the Mac's preview), and whether the new model predicts prices.

### Good to know
- Reports from before this show a note instead of the cash flow model until you press **Refresh**. Your own saved case is kept.

## Cheaper AI and a sharper look (2026-12-03)

### Added
- **Delete** on every line of the list of company reports, and as a proper button on each report.
- **Charts on the home page:** the latest backtest and the latest company.

### Changed
- **AI cost:** news is now read by Claude Haiku 5.5, the cheapest model. Two real readings cost $0.0014 each. A reading is
  used again for a day, so refreshing a report repeatedly doesn't cost more.
- **Better labels:** the AI now ignores headlines that only mention the company, and analysts' ratings, which the rating
  already counts elsewhere.
- **Text is larger and grows with the screen,** and short pages fill it.
- **Look:** hard edges, see-through tiles, and gradients in charts and bars. Scores are green from 60 and red up to 40.
- The neon yellow is now a gold. Warnings are more orange, so that the two differ.
- **Price target weights:** the company's own history 40%, cash flow model 25%, similar companies 15%, Wall Street's average
  target 15% and news sentiment 5%. Before, it was 35%, 30% and 35% without the last two. Existing reports need a **Refresh**.
- **Limit on own history:** the P/E or P/S can move back towards its usual level by at most half of today's.
- The rating score is shown with one decimal, since 40.3 and 40 can be different ratings.

### Fixed
- The yellow price line ran through the whole Estimates of value section. The price is now one marker in its own row, and
  each estimate shows its distance from the price in percent.
- The Delete button in the list of backtests could be out of view.

### Verified
- The AI reading now works with a real key, on Apple and Crocs.
- The new target was worked out for 14 stored reports. Without the limit, Etsy's would be $167 and Nvidia's $325. Now they are
  about $98 and $220, against $98 and $239 from Wall Street.
- **Not verified:** whether the new weights predict prices better. They are a judgement.

## Redesign: two main features (2026-12-03)

The app is now about two things: the **algorithm backtester** and the **equity research report**. The home page
shows both side by side.

### Research report
- **Rating:** Outperform, Peer Perform or Underperform, from seven components with visible weights.
- **12-month price target,** from the company's usual multiple, similar companies and a cash flow model.
- **Street and sentiment tab:** analysts' ratings, price targets, estimates, earnings surprises and the latest changes by
  firm. Also short interest and Reddit mentions, which don't count in the rating.
- **News sentiment read by AI,** with 10% of the weight. Claude labels recent headlines, and a fixed rule scores them.
  It needs an Anthropic API key in `.env`. Without one, the other components share its weight.
- **Any US-listed company that files a 10-K,** one ticker at a time. The S&P 500 download is no longer needed.
- Similar companies are chosen better, using Yahoo's finer list of industries first.

### Backtester
- **Every backtest includes the robustness checks.** There is no separate validation any more.
- **The holdout is now the Out-of-sample tab** of a backtest, and its result is saved in the same report.
- **Strategies, results and forward tests are on one page.**

### Look
- Black background, flat tiles, green and red for gains and losses, and a ticker search on every page, in the style of
  Robinhood Legend.

### Removed
- Paper portfolios.
- The S&P 500 score page and the Sentiment and Score tabs. The test that showed the old score didn't predict returns still
  runs from the command line.

### Fixed
- Convertible debt was missing for some companies, such as Hims & Hers.

### Not verified
- **The rating's weights and the target haven't been tested on the past.** They are a judgement.

### Worth knowing
- Press **Refresh** on older company reports to give them a rating.
- Older validations are no longer listed. Their files are still in `storage/`, and running the strategy again takes
  seconds.
- A company near a cut-off can change its rating because of one component, so look at the score too.

## Phase 11: Investibility score (2026-12-03)

### Added
- **Investibility score page:** every S&P 500 company ranked against its sector, with search, a sector filter and
  a choice of order. The first download takes an hour or two, and later updates about a minute.
- **Method tab:** all 21 measures and every weight.
- **Backtest tab:** the score tested on the index as it was every month from 2012 to 2024.
- **Score tab in company reports:** each measure next to the sector's median, and strengths and weaknesses in words.
  It also works for companies outside the index.
- **Holdout test** of the score on the time since 2025. It needs a confirmation and is recorded. It hasn't been run.
- A company without a report now offers to create one, so the ranking can link to every company.

### The result
- **The score did not predict returns.** The top fifth earned 12.8% a year and the bottom fifth 15.2%. The difference
  can't be told apart from chance.
- A separate calculation from raw prices gave nearly the same difference. The weights haven't been changed.

### Fixed while testing on real data
These also affected company reports from Phase 8. **Refresh older reports to correct them.**
- Debt was far too low for Oracle, Illumina, Verisign, Air Products and some others, which report it under other names.
- Ford, AES and Deere only publish part of their debt in a readable form. Their reports now say so, and they get
  no EV/EBITDA.
- Free cash flow was too high for companies whose capital spending wasn't found, such as NextEra and EOG. More names
  are now read, and otherwise it shows a dash.

### Worth knowing
- Companies that were taken over or failed mostly have no free prices. 66% of members could be scored in 2012 and
  95% in 2024.
- Old reports have no score until they are refreshed.
- The Data page now lists about 700 tickers, because the score needs them.

## Phase 10: Sentiment (2026-12-03)

The **Sentiment** tab of a company report.

### Added
- **Filing tone:** the share of negative, positive, uncertain and litigious words in four annual and two quarterly
  reports, with the change. It uses the Loughran-McDonald word lists, made for financial text.
- **Consumer sentiment**, for companies that sell to consumers. It is marked as experimental and hidden until you ask
  for it. It shows how often the company's Wikipedia article is read, and the University of Michigan survey.
- The Score tab can include the Wikipedia figure, to see what it would change.

### Left out
- **Reddit:** it refuses automated requests without an approved account.
- **Google Trends:** it has no official public way to get the data.

### Worth knowing
- Counting words misses context. "We had no losses" counts as negative.
- The word lists may not be passed on, so the app downloads them and they aren't in this repository.

## Bug check after Phase 9 (2026-12-03)

Reports on 15 more companies were built and read for errors, and the new code was reviewed.

### Fixed

- A paper portfolio could refuse every later trade, even sales. This happened when the price jumped overnight and an order could only be partly filled. The trade list now also shows how much of an order was filled.
- A thesis saved while its report was refreshing was overwritten.
- If an update from the SEC or of prices failed, a report used the older data without saying so. It now shows a warning.
- If the list of industries couldn't be updated, the whole refresh failed. It now uses the older list and shows a warning.
- General Electric's "Management discussion" comparison was really its list of exhibits. GE's annual report has its own layout, so the section is now listed as not found.
- Two downloads waiting for each other could hold up backtests. Four jobs can now run at once instead of two. This was found by reading the code and not reproduced.

### Worth knowing

- Berkshire Hathaway (BRK.B) can't have a report, because the SEC's data has no total share count for it.
- The SEC's data service lacks NextEra's (NEE) last two quarters, so its report uses older figures and says so.
- If a ticker in a paper portfolio is delisted, the app keeps trying to update it every hour. This is harmless.

## Phase 9: Filing analysis (2026-12-03)

The **Filings** tab of a company report.

### Added
- **Wording changes:** the risk factors and management discussion of the latest 10-K and 10-Q against
  the same report a year earlier, with new, removed and reworded text marked.
- **Insider trades:** what directors and officers bought and sold over the past year, and how much of
  it was planned in advance.
- **Fund holdings:** the largest holders, buyers and sellers, from the SEC's 13F data. This is a 200 MB
  download that you start with a button. It then works for every company.
- **Announcements:** a year of 8-K filings with their subjects and links.
- **Earnings quality:** seven checks, such as profit that doesn't turn into cash, or inventory
  growing faster than sales.

### Checked
- Wording was compared for 16 companies. The sections were found in nearly all of their filings.
- Berkshire Hathaway's stake in Coca-Cola comes out at the published 9.3%.

### Fixed while testing on real data
- Exxon's sales of shares in another company counted as insider sales of Exxon.
- Exxon changed its security code in 2026, which hid nearly all of its holders.
- Managers without a report for the earlier quarter looked like huge buyers. They now show
  "No earlier report".

### Worth knowing
- JPMorgan's 10-Q has an unusual layout and isn't compared.
- The thresholds of the earnings checks are judgements, and haven't been tested against later returns.

## Phase 8: Company reports (2026-12-03)

Enter a ticker on the new **Company reports** page to get a report with five tabs. It needs the SEC
contact in `.env`. A report takes up to a minute or two the first time.

### Added
- **Summary:** price against SPY, and a chart with every estimate of the share's value next to
  its price.
- **Valuation:** a ten-year cash flow model that starts from the company's own history. Change any
  assumption and the value updates. It has bear, base and bull cases, a sensitivity table and the growth that
  today's price implies. You can save your own case.
- **Comparable companies:** chosen by industry and size, or by you, with the price their multiples imply.
- **Business:** ten years of results, revenue by segment, product and region, and use of cash.
- **Thesis:** your own view, catalysts and what would prove you wrong. Refreshing keeps it.

### Checked
- The cash flow model is tested against examples worked out by hand, and implied growth gives back
  the price it started from.
- Reports were made for Apple, Costco, Home Depot, JPMorgan, Netflix, Palantir, PepsiCo and Realty
  Income, and opened in Chrome, also at phone size for Apple.

### Not checked
- Values weren't compared with professional estimates. They depend on the assumptions, so treat the base case
  as a starting point.

### Worth knowing
- Banks, insurers and property trusts have no cash flow model, and are compared on P/E and P/B.
- Funds, most foreign companies, and a few with several share classes (Berkshire Hathaway, Visa)
  can't be covered.
- Automatic peers follow old industry codes. Check them before you rely on the comparison.

## Phase 7: Forward testing and paper portfolios (2026-12-03)

### Added
- **Forward tests:** "Start forward test" on a report freezes the code and settings. From then on
  every decision is logged after the market closes and fills at the next open. The page compares
  the result with what the backtest led you to expect.
- **A log that shows tampering:** each entry contains the hash of the one before. If one is changed, the
  test is marked as altered.
- **Daily updates:** while the app runs, it fetches new prices after each close. If it was off, it
  catches up and marks those decisions as late. Turn it off with `TEARSHEET_SCHEDULER=false`.
- **Paper portfolios:** buy and sell with pretend money, with the same report as a strategy. Trades entered for a
  past date are marked as backdated.
- Results now show a fourth step, Forward test. Deleted tests stay listed.

### Checked
- Deciding one day at a time gives exactly the same account as a backtest.
- In Chrome, on a copy of the real data: starting a forward test and reading its first decision,
  and creating a portfolio with three trades.

### Not checked
- No forward test has run for more than one real trading day yet. Later days are only tested with
  made-up prices.

### Tests for Phases 7, 8 and 9
- 427 backend tests, up from 339, and 50 frontend tests, up from 32.

## Phase 6: Validation tools (2026-12-02)

Checks on whether a good backtest is likely to be real, from the browser or with
`make validate STRATEGY=trend_spy`.

### Changed
- **Backtests now stop on 31 December 2024.** Data from 1 January 2025 is locked as a holdout, for
  one final test. Use `--holdout` or the button on a validation report. Every look is logged. The
  date can be set in `.env`, but is meant to be left alone.
- The example strategies have a `grid` of parameters. `trend_spy` needs 250 days of history
  instead of 200, so it starts a little later when no start date is given.

### Added
- **Walk-forward:** picks the best parameters on 3 years of data, trades the next year, and repeats.
- **Range of outcomes:** reshuffles the returns into 2,000 alternative histories to show how
  different things could have been, and how often the strategy would have beaten SPY.
- **Deflated Sharpe ratio:** allows for how many versions were tried. Every version is counted
  automatically.
- Validation reports, and a record of every look at the holdout.

### Changed after first use
- Report sections are named after the method, such as "Walk-forward analysis", instead of being
  written as questions.

### Checked
- The deflated Sharpe ratio matches the worked example in the original paper.
- The spread of the reshuffled histories matches the exact formula to within 3%.
- Multiplying every locked price by 50 changes nothing in a validation.
- Earlier walk-forward steps are identical when later data is removed.

### Worth knowing
- The example strategies were run on data up to December 2026 before the holdout existed, so it
  isn't truly unseen for them.
- In walk-forward tests, `trend_spy` did worse than SPY (Sharpe 0.34 against 0.46).

## Phase 5: Backtesting in the browser (2026-12-02)

You can write, run and read backtests without the command line.

### Added
- **Strategies page:** lists the files in `strategies/` and creates new ones from two templates.
- **Editor:** Python highlighting, autocomplete for the strategy API and a reference panel.
  Cmd+S saves and Cmd+Enter runs. Errors are marked on the line they came from.
- **Results under the code:** a chart, the main numbers against SPY, warnings and printed output,
  with a link to the full report. Runs can be cancelled.
- **Missing data** can be downloaded with one click, after which the run starts again.
- **Data page:** shows what is stored, adds tickers and updates everything.
- Unsaved code survives leaving the page. If a file was also edited elsewhere, you choose which
  version to keep.

### Added after first use
- Strategies, backtests and validations can be deleted from their lists, with a second click to
  confirm. Deleting is permanent. It doesn't reset the count of versions tried or the holdout log.

- **One Results page** replaces the separate Backtests and Validation pages. Results are grouped by
  strategy, with a progress line from backtest to validation to holdout test.
- Each report shows the same progress for exactly its own code and settings, with a Validate button
  if that hasn't been done. Changing the logic or settings starts the line again. Changing only
  comments, the grid or the dates doesn't.
- Backtests from before the holdout existed are marked "includes holdout data".

### Security
- The web app can now run code, so other websites open in your browser are blocked from using it.
- Docker can now write to `strategies/`. It was read-only before.

### Checked
- In Chrome, on a copy of the real data: creating a strategy, downloading what it needed, a
  backtest, a code error, an edit conflict, a validation, the holdout test and phone-sized pages.

### Tests for Phases 5 and 6
- 339 backend tests, up from 269, and 32 frontend tests, up from 11.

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
