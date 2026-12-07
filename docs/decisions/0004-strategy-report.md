# 4. Strategy report and benchmarks

Status: accepted, 2026-12-02

## Decisions

**A report is plain JSON, saved once.** The page draws from that file alone and never reruns
the strategy. The same files can later feed a public read-only demo with no backend.

**The risk-free rate comes from the monthly factor file.** The daily file rounds it to 0.01% a
day. For September 2026 those daily values add up to 0.21%, against a true 0.31%. The monthly
rate is spread evenly over its trading days, and the last known rate is carried forward for
months that aren't published yet.

**Factor attribution uses Newey-West standard errors.** Daily returns have changing volatility
and some autocorrelation, so textbook errors make results look more certain than they are.
The regression is about 20 lines of NumPy, tested against values from statsmodels.

**The page says when alpha is indistinguishable from zero.** A t-stat also assumes one strategy
was tried. The validation tools ([decision 6](0006-validation.md)) show how many versions were tried.

**Win rate counts whole positions, not trades.** A position runs from its first purchase until
it is fully sold, and its profit includes dividends and costs. Monthly rebalancing creates many
small trades that mean little one by one.

**Undefined metrics are blank.** A strategy that never traded has no Sharpe ratio, rather than
one of zero.

## Benchmark method

`benchmarks/compare.py` runs the same strategies through Tearsheet and backtrader on seeded
random prices. Both place the same share orders at each close and fill them at the next open
with a 0.1% commission. The script fails if any day's account value differs by more than one
part in a billion, so it checks accuracy as well as speed.

What it doesn't show:
- Process startup, loading data and building the report aren't timed.
- Splits, dividends, spread and shorting aren't in the comparison. Hand-computed tests cover
  those.
- backtrader is written in plain Python. Other compiled or vectorized engines would be closer.
- The gain is small for one stock, where most of the time goes to the strategy's own Python code.
