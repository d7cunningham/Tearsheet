# 10. The investibility score, and a test of it

Status: replaced in company reports by [note 11](0011-rating-and-target.md). The code that ran this test was removed
on 2026-12-07 and is in the git history. Its list of the S&P 500's past members stays, as
`tearsheet members update`, because backtests use it.

## Result

The score has not predicted returns. From January 2012 to December 2024, after costs:

| Portfolio | Return a year | Sharpe ratio |
|---|---|---|
| Top fifth | 12.8% | 0.71 |
| Bottom fifth | 15.2% | 0.74 |
| All scored companies, equally weighted | 13.9% | 0.76 |
| SPY | 14.5% | 0.83 |

The top fifth earned 2.6% a year less than the bottom fifth. The t-stat is -1.2, so this can't be told
apart from zero. The average monthly correlation with the next month's return is -0.011. No component
does better than chance either. Leaving out filing tone changes little. For consumer companies,
adding article views didn't help (-7.5% a year against -5.6%, and neither is clear).

The result was checked in three ways. A separate calculation from raw prices, without the engine, gave a
difference of -2.9% before costs. The top fifth moves with the profitability, value and momentum factors, so
the score does pick the companies it is meant to. On made-up data with a known link, the same code finds it.

**The weights stay as they are.** Changing them until the past looks good would prove nothing. The score is
useful for describing a company against its sector, and isn't evidence that its shares will do well.

Possible reasons, which weren't tested:

- These effects are published and widely traded, and large US companies are the hardest place to find them.
- Value did badly in this period.
- Missing companies. See below.

## Decisions

**Weights were set before any test:** 18% each for valuation, quality, growth, momentum and financial health, and
10% for filing tone. Equal weights are the choice that claims the least. Tone gets less because the evidence for it is weaker.

**Every measure is a percentile within the sector,** so that a utility isn't marked down for having debt. Sectors are
the Fama-French 12 industries. Banks, insurers and property companies have their own measures.

**The index is rebuilt as it was.** Testing today's members on the past would only include companies that did well
enough to be members now. Past members come from Wikipedia's lists and number between 497 and 506 in every
year since 2010.

**Only what was filed before a day counts on that day.** The same code gives today's scores and past ones. A test checks that past scores are identical
with and without later data.

**Fifths are formed within each sector** and traded by the normal engine, with the same delay and costs. "All scored"
is the fair comparison, because it has the same gaps in the data.

**The holdout is separate.** The test stopped at the end of 2024, and the time since then was never looked at.

**Reasons are templates filled with figures.** A measure in the best or worst fifth of its sector becomes a sentence. Nothing says buy or sell.

**Unknown isn't zero.** If a company pays more interest than its known debt could cost, its debt counts as unknown.
The same goes for free cash flow without capital spending. Missing components pass their weight to the others.

## How often it was run

The test was run three times before the holdout. Between runs, only errors were fixed: Exxon's missing
industry, debt reported under unusual names, and Nike not counting as a consumer company. The difference between
top and bottom was -2.6%, -2.8% and -2.6%.

## Known limitations

- **Survivorship bias is smaller, but not gone.** Free sources have no prices for most companies that were taken over or failed. 66% of members
  could be scored in 2012 and 95% in 2024.
- Industry codes are today's, also for the past.
- Wikipedia's list of changes can contain mistakes.
- Some sectors are small. Telecommunications and consumer durables have about seven members each, so one company moves a percentile by 14.
- Banks have an industry group together with property trusts, which are quite different.
- For a few companies, the SEC's data gives only part of the cost of sales, which makes their gross profit too high. C.H. Robinson is one.
- Today's scores count words in the main document, and past ones in the whole filing. They are only compared with their own kind.
