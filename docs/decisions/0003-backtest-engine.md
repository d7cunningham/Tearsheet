# 3. Backtest engine

Status: accepted, 2026-12-02

## Decisions

**Two ways to write a strategy, one set of accounting.** `Strategy` makes decisions bar by
bar. `SignalStrategy` returns all its target weights at once. Both use the same compiled
(Numba) function to fill orders, charge costs and apply corporate actions. A test checks that
they agree to 12 digits on random markets with splits, dividends, shorts and costs.

**Look-ahead protection differs by style, because the risk does.**
- A `Strategy` is only handed data up to the current bar, as new arrays that don't lead back
  to the full history.
- A `SignalStrategy` sees everything, so it could cheat by accident with `shift(-1)` or a
  full-sample average. The engine re-runs it on data cut off at up to six dates and rejects it if
  any earlier weight changes. This is a strong test, not a proof: a leak affecting only dates
  between the cuts could get through.
- In both, orders fill at least one bar after the decision. `delay=0` is an error.

**Rebalance at the start of a period, not the end.** Knowing that today is the month's last
trading day takes tomorrow's date. The first trading day can be recognised live.

**Simulate the real account.** The engine holds as-traded shares. Splits change the share
count, and dividends arrive as cash on the ex-date. Strategies see adjusted prices, scaled so
the current bar shows its real price. Scaling to the latest price instead would reveal future
splits.

**One rule limits buying: longs plus shorts can't exceed `max_leverage` times equity after
costs.** Orders that reduce risk always go through. Orders that add risk are scaled down
together to fit. At the default of 1.0, cash can't go negative through trading.

**Costs are on by default.** A 2 bp spread, 1 bp of slippage and a 5% yearly borrowing rate.
These suit liquid large caps and are too low for small companies.

**Strategies run in a separate process** with a time limit, a memory cap and a nearly empty
environment. Results come back as plain arrays. Pickle would let strategy code run in the
parent. This contains mistakes, not attacks: the process can still read files and use the
network.

## Known limitations

- Daily bars only, with no limit or stop orders.
- Orders fill in full, whatever the day's volume. The optional impact model makes large
  orders expensive instead.
- Idle cash earns nothing, which understates strategies that are often out of the market.
- Dividends arrive on the ex-date, a few weeks earlier than in reality. Taxes are ignored.
- A position whose price history ends is sold at the last price by default. That is generous
  for bankruptcies; `delisting_recovery` lowers it.
