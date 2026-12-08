# Changelog

What was built in each phase, newest first. The reasons behind major choices are in [docs/decisions](docs/decisions).

| Phase | Scope | Status |
|---|---|---|
| 1–4 | Data layer, backtest engine, strategy report, speed benchmarks | Done |
| 5–7 | Browser editor, validation tools, forward testing | Done |
| 8–10 | Company reports, filing analysis, sentiment | Done |
| 11 | Investibility score, and a backtest of it | Done: it didn't predict returns |
| – | Redesign around the two main features | Done |
| 12 | Sector reports and export | Partly done: Excel export only |
| 13 | AI context | Done: news sentiment, reasons for the rating and target |
| 14 | Polish and write-ups | In progress |

## 2026-12-07: Simpler backtester settings
- The editor shows only the period, starting cash and comparison. Leverage, fills, costs and walk-forward fold away under Advanced settings, which opens itself if any of them were changed.
- Any ticker can be the comparison: one that isn't downloaded is fetched with the strategy's data, instead of being left out with a command-line hint.
- Backtester and Research share one control in the top bar, with an icon each, and the Guide moved to the right.
- A comparison whose history starts after the backtest says which start date would include it, and a figure that rounds to 0% is no longer coloured as a gain or loss.

## 2026-12-07: Presentation pass
- **Home page** leads with the two tools side by side, each with three points, under three figures that cover both. No charts or recent lists.
- **Guide** tab explains in plain words how backtests, validation and the research report work.
- **Backtest reports** have four tabs: Summary, Performance, Trades and Validation. Robustness and out-of-sample became Validation, with a one-line verdict on the summary.
- **Company reports** open with the written reasons as two short blocks (strengths and weaknesses only when there are none). The Valuation tab sets out the price target step by step: each method's estimate in plain words, their weighted average, then the target. News moved to the filings tab, and the notes tab was removed. Wall Street's recent target counts each firm once and takes the median, so one firm can't drag it down.
- **Strategies** can trade `universe = ["sp500"]` and import SciPy, scikit-learn and CVXPY. A [porting guide](docs/porting-from-quantconnect.md) covers bringing strategies over from QuantConnect.
- **Backtests on financials** start when most members' SEC financials begin (late 2010), with a note, instead of warning about every company. A solver's rounding no longer fails validation as excess leverage.
- The unused investibility score code was removed. Its list of S&P 500 members stays as `tearsheet members update`.
- The README links a demo video from the top, with the home page screenshot as its thumbnail.

## 2026-12-07: Index membership
- Strategies can read S&P 500 membership by day (`sp500_member`), so they pick from the index as it was, not today's.
- ETFs no longer stop backtests that use company financials.

## 2026-12-03: Accuracy audit and polish
- **Engine audit.** A separately written simulator matched the engine's account value on every day for 25 random portfolios. Backtrader matched three more, and SPY's yearly returns match the published ones.
- **Look-ahead checks fixed.** The checks on `SignalStrategy` missed strategies that peek only on rare days. They now catch them in 20 of 20 tries.
- **Interest on idle cash.** Idle cash now earns the Treasury bill rate.
- **Probabilistic Sharpe ratio** replaced the deflated one, and a cost sweep from 0 to 50 bp was added.
- **Excel export** of company reports, with live formulas. An independent recalculation matched all 2,003 results.
- **Cash flow model rebuilt.** It now uses analysts' forecasts, an exit multiple and mid-year discounting.
- **Rating simulation.** 63,984 past ratings and 5,000 sets of weights were tested. The rating didn't predict returns, and that is now stated in the app.
- **Search and design.** Companies can be found by name, with typo tolerance, and the design was moved to green and red.

## Redesign: two main features
The app was reorganised around the **algorithm backtester** and the **equity research report**:
- Company reports gained a rating, a 12-month price target and analysts' data.
- News sentiment is now read by Claude Haiku.
- Robustness checks run on every backtest, and the S&P 500 score page was removed.

## Phases 8–11: Equity research
- **Company reports** for any US company that files a 10-K:
  - A ten-year cash flow model with bear, base and bull cases.
  - Comparable companies and ten years of financials.
  - Revenue by segment and region.
  - Your own thesis, which survives a refresh.
- **Filing analysis:**
  - Wording changes in the latest 10-K and 10-Q.
  - Insider trades and fund holdings from 13F filings.
  - 8-K announcements, and seven earnings-quality checks.
- **Investibility score**, tested on the S&P 500 as it was each month from 2012 to 2024. The top fifth did *worse* than the bottom fifth (12.8% against 15.2% a year), so the score is not presented as a forecast.

## Phases 5–7: Backtester in the browser
- **Editor:** write strategies in a browser editor with autocomplete. Missing data downloads with one click.
- **Validation:**
  - Walk-forward analysis and a bootstrap of 2,000 resampled histories.
  - A holdout period from 2025 on, where every look is logged.
- **Forward tests:** freeze a strategy and log a decision after every close in a tamper-evident hash chain. Deciding one day at a time gives exactly the same account as a backtest.

## Phases 1–4: Data, engine and reports
- **Data:**
  - Prices from Yahoo Finance.
  - Point-in-time SEC financials, where a filing counts from the day after it was filed.
  - Share counts that stay correct through splits.
- **Engine:**
  - Two strategy styles, one decided bar by bar and one computed all at once.
  - Costs, shorts, dividends and delistings.
  - Strategies run in a separate process with time and memory limits.
- **Accuracy and speed:** matches backtrader to about 15 digits and runs up to 270 times faster. SPY buy-and-hold since 2005 is within 0.6 points of the total return index.
- **Reports:** Sharpe, Sortino, drawdowns, monthly returns, and attribution to the Fama-French factors plus momentum.

## Known gaps
- Free data lacks most delisted companies, so backtests on individual stocks keep some survivorship bias.
- The Excel export hasn't been opened in Microsoft Excel itself, only in other programs.
- No forward test has run for more than a few real trading days.
