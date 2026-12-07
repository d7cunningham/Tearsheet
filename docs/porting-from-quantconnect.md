# Porting a strategy from QuantConnect

A QuantConnect algorithm and a Tearsheet strategy are built the same way: a class that runs on a
schedule, reads data and sets target weights. Most of a port is renaming.

## Names

| QuantConnect | Tearsheet |
|---|---|
| `class Algo(QCAlgorithm)` | `class Algo(Strategy)` |
| `initialize()` with `set_start_date` and `set_cash` | Class settings. Dates and cash are run settings in the editor |
| `add_equity("SPY")` | `universe = ["SPY"]` |
| Universe selection by fundamentals | `universe = ["sp500"]`, filtered each month with `data.current(...)` |
| `schedule.on(date_rules.month_start(), ...)` | `schedule = "monthly"`, and the method is `on_bar` |
| `set_warm_up(252)` | `warmup = 262`. Count the longest `history` you read, plus a few days |
| `self.history(symbols, 252, Resolution.DAILY)` | `data.history("close", 252)`: one column per ticker |
| `security.fundamentals.valuation_ratios.pe_ratio` | `fundamentals = ["net_income", "market_cap"]`, then `data.current("net_income")` |
| `set_holdings(symbol, 0.1)` | `portfolio.set_weight("SPY", 0.1)` |
| `set_holdings([PortfolioTarget(...)], liquidate_existing_holdings=True)` | `portfolio.set_weights({...})` |
| `self.portfolio.total_portfolio_value` | `portfolio.equity` |
| `self.debug(...)`, `self.log(...)` | `print(...)`. Output appears under the result |

Strategies can import numpy, pandas, SciPy, scikit-learn and CVXPY. Each run has 120 seconds and
4 GB of memory, or 15 minutes for the walk-forward analysis.

## What behaves differently

- **Fills.** An order placed at a close fills at the next day's open, paying half of a
  2 bp spread and 1 bp of slippage. QuantConnect's defaults fill at different times, so expect
  small differences even in a faithful port.
- **Prices are rescaled every bar.** `history` adjusts past prices for splits and dividends, scaled
  so that today's bar shows today's traded price. A return worked out from two prices read on the
  same bar is right. A ratio of prices saved on different bars is wrong across a dividend. To
  measure a return since an earlier decision, save its date and read both prices from today's
  `history`.
- **Financials are as first reported.** Each SEC figure counts from the day after its filing, so a
  strategy never sees a restated number early. There are no analyst estimates, so forward
  earnings yields become trailing ones.
- **The universe is fixed up front.** QuantConnect adds companies as selection picks them. Here the
  universe lists everything a strategy could ever hold, and `on_bar` chooses among them. With
  `"sp500"`, the field `sp500_member` says which companies were in the index on each day.
- **No intraday data, options or futures.** Only daily bars of US stocks and ETFs.

## Data limits

- Prices come from Yahoo Finance, which lacks most companies that were taken over or went bust.
  With `"sp500"` those are left out with a warning, and the result leans a little towards
  survivors. QuantConnect's data includes them.
- QuantConnect's fundamental universe covers the whole market. The members list here covers the
  S&P 500 only, so a strategy on the largest 2,000 stocks becomes one on the largest 500.
- Data from 2025 on is kept for one out-of-sample test, so a backtest stops at the end of 2024.

## Checking a port

1. Run the original and the port over the same dates, and compare the number of trades and the
   yearly returns before anything else.
2. Print a few months of scores or weights from both. A difference usually traces back to a
   factor, not to the engine.
3. When both look alike, run the validation. Walk-forward analysis and the probabilistic Sharpe
   ratio show how much of the result is likely to hold up.
