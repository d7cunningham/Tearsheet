# 6. Validation

Status: accepted, 2026-12-02. Updated 2026-12-03: these checks are now part of every backtest, and the
holdout is the Out-of-sample tab of its report.

## Decisions

**The holdout is one fixed date for everything,** 1 January 2025 by default. Every backtest and
validation stops the day before. A date that moved with the calendar would leak a little each day,
and one per strategy would let the same data be used again under another name. It can only be
changed in `.env`, not with a button.

**Looking at the holdout is logged before the result is known.** A run that crashes or disappoints
still counts. The report says how many looks there have been.

**Parameters are class attributes, and `grid` lists values to try.** Changing a parameter is the
same as editing the number in the file, so strategies need no special code.

**Walk-forward trades one real account.** At each step the version with the best Sharpe ratio over
the training window takes over the existing positions and pays to change them. Joining up
separate backtests would skip those costs. The new version makes its first decision at the close
of its first test day, so its trades happen the day after.

**The bootstrap resamples blocks averaging 21 days** (Politis and Romano's stationary bootstrap).
Single days would destroy volatile spells and make deep falls look rarer. The benchmark is
resampled on the same days, so the comparison keeps their correlation. Its variance is tested
against the exact formula.

**The deflated Sharpe ratio counts versions automatically.** Every backtest and grid value is
logged. A version is identified by its logic, parameters and settings, so reformatting or
comments don't add one, and repeating a run doesn't either. Deleting a report doesn't remove its
versions, or hiding the failures would make the survivor look better. The formula is tested against the worked
example in Bailey and Lopez de Prado (2014).

**Every backtest runs the checks.** They were a separate action at first, so that nobody would tune
against them. In practice that made two kinds of report about one strategy, and a backtest
without checks is the more misleading one. The count of versions tried still grows with every edit, which is
the protection against tuning. The holdout stays a deliberate step.

## Known limitations

- Versions are counted by class name. Renaming the class starts again from zero, and so does
  trying ideas in another tool.
- Versions are treated as independent. Similar ones aren't, which makes the result cautious.
- The deflated Sharpe ratio asks whether the Sharpe ratio is above what luck would give, not whether
  it beats the market. Holding shares can pass. Compare with the benchmark as well.
- The bootstrap can only reuse days that happened.
- The holdout isn't hidden from strategy code that reads files directly, and nothing stops you
  from knowing what markets did after 2025.
- The example strategies were run on data up to December 2026 before the holdout existed, so it
  isn't truly unseen for them.
