# 7. Forward tests and paper portfolios

Status: accepted, 2026-12-03

## Decisions

**A forward test freezes a saved report, not a file.** The code and settings are copied, so editing
the strategy later changes nothing. A changed strategy needs a new test.

**The log holds decisions, and the account is always recalculated from it.** Storing account values
would allow them to disagree with the orders. A dividend or split that Yahoo corrects later can
therefore change past values slightly, but never a decision.

**An order fills at the first market open after the moment it was logged.** If the app was off for
three days, the three decisions are still made, each with the data of its own day, but they trade
late and are marked as late. Filling them at the open they missed would be hindsight.

**Every entry contains the hash of the one before it.** Changing, removing or reordering entries
breaks the chain, and the test is then shown as altered instead of as a result. This doesn't stop
someone from rewriting the whole file. The page shows the latest hash so that it can be put
somewhere with an independent date, such as a pushed commit.

**Backtests and forward tests share the engine.** Deciding day by day gives exactly the same account
as a backtest over the same days. That is tested for three kinds of strategy and two order delays.

**Deleted tests stay on the list.** Otherwise it would be easy to start ten and keep the best.

**The schedule is a thread in the API process.** It looks for new prices every few minutes and
does nothing while up to date. A separate scheduler would be another thing to run and configure.

**Paper portfolios are a list of trades.** Their history is calculated with the same engine, so
splits, dividends and costs are handled alike. A trade can be entered for a past day, but is then
marked as backdated. Nothing is hash-chained here, because trades can be taken back.

## Known limitations

- Decisions are only made while the app is running.
- Holidays aren't in a calendar. A trade after a close waits until a day with prices appears.
- Expected ranges come from the backtest or validation the test started from, so they are as
  optimistic as it was.
