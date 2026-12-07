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
  full-sample average. The engine re-runs it at up to six dates with another future, and rejects it
  if any earlier weight changes. The futures are no data at all, and two in which prices halve or
  double and volumes jump. Cutting the data off alone missed strategies that peek only on unusual
  days: one that sold before every 7% fall passed 19 times out of 20. With the jumps, 11 kinds of
  peeking were caught every time on 20 sets of real shares, and 7 honest strategies always passed.
  It is still a strong test and not a proof.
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

**Idle cash earns the Treasury bill rate,** as it would in a money market fund. Without that, a
strategy that is often out of the market looks worse than it is, and its Sharpe ratio is charged for
a return that it could have had. Money from short sales is collateral and earns nothing. Results from
before this keep their old accounting.

**Results that can't be trusted say so.** A backtest warns about orders for more than 5% of a day's
volume, and about price moves that look like mistakes in the data while a position was held.

**Strategies run in a separate process** with a time limit, a memory cap and a nearly empty
environment. Results come back as plain arrays. Pickle would let strategy code run in the
parent. This contains mistakes, not attacks: the process can still read files and use the
network.

## Known limitations

- Daily bars only, with no limit or stop orders.
- Orders fill in full, whatever the day's volume. Large ones only lead to a warning, unless the
  optional impact model is used.
- Dividends arrive on the ex-date, a few weeks earlier than in reality. Taxes are ignored.
- A position whose price history ends is sold at the last price by default. That is generous
  for bankruptcies; `delisting_recovery` lowers it.
