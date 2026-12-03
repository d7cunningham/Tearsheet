# 12. Simulations of the rating's weights

Status: accepted, 2026-12-03. The weights and components of [note 11](0011-rating-and-target.md) stay as they are.

## Question

Would other weights or components have made the rating better at telling which shares do well?

## Method

Today's rating was rebuilt for every S&P 500 member on the first trading day of each month from January 2012 to December 2024,
with what had been filed and traded by then: 63,984 ratings of 544 companies. The app's own code chose the similar companies, ran
the cash flow model, set the target and scored the components. Each was compared with the return over the next 1, 3, 6 and 12
months, less that of its sector.

- **Not included:** analysts and news (20% of the score), as there is no free history of them. Growth in the model came from the
  past and not from forecasts. Similar companies came from the index only.
- **The out-of-sample period,** from January 2025, wasn't touched.
- The t-stats allow for overlapping periods. Between -2 and 2 is what chance often gives. With 31 things tested, one or two
  beyond that are expected from chance alone.

## Results

Correlation between the ranking and the return over the next 12 months:

| | All years | t-stat | Until June 2018 | After |
|---|---|---|---|---|
| **Rating score** | -0.026 | -1.5 | -0.058 | 0.011 |
| Valuation | -0.019 | -0.7 | -0.044 | 0.011 |
| Growth | -0.022 | -1.0 | -0.043 | 0.001 |
| Quality | 0.029 | 1.5 | 0.015 | 0.045 |
| Financial health | -0.026 | -2.2 | -0.029 | -0.022 |
| Momentum | 0.011 | 0.5 | 0.011 | 0.010 |
| Tone of the latest 10-K, not in the rating | -0.003 | -0.2 | -0.012 | 0.007 |
| Share buybacks, not in the rating | 0.039 | 1.7 | 0.034 | 0.045 |
| Low volatility, not in the rating | 0.028 | 0.6 | 0.036 | 0.021 |

0.05 would be good. Nothing here is clearly different from zero, in the useful direction.

**The rating didn't predict returns.** A year later, Outperform shares were 0.9% behind their sector (t-stat -1.8) and Underperform
shares 0.3% behind (-0.3).

**Other weights wouldn't have helped.** 5,000 random sets of weights were tried:

- 76% of them beat the current weights on the whole period, and the best has 75% on quality. But that is hindsight.
- Choosing the best set each year from the past only, and using it for the next year, gave a correlation of 0.007, against -0.003 for the current
  weights and 0.005 for equal ones. The difference has a t-stat of 0.3. One month ahead there was none at all.
- The choice jumped from 89% momentum to 75% quality, which is what fitting to noise looks like.
- The same search on data where each company got another company's returns found something at least as good in 15% of cases.

**The label doesn't depend much on the weights.** Moving each weight by about 30% leaves 90% of ratings the same, and none
went from Outperform to Underperform.

**The price target didn't predict returns either.** None of the gap between price and fair value closed within a year, in any of the three
valuation methods (0.5%, 0.1% and -0.4% of it, all with t-stats below 0.4). The target missed by 30 points on average, and simply
assuming the required return missed by 23.

## Decision

**Nothing changes.** Weights chosen because they fit this period would look better and be no better. The components stay because they
describe a company the way an analyst would, which is what the report is for. The app now says that the rating was tested and didn't
predict returns, where it used to say that it was untested.

**10-K tone stays out.** It had no effect here or in note 10.

**Buybacks and quality are the two to watch.** They pointed the right way in both halves. That isn't enough to act on.

**The target still assumes that half of the gap closes.** The test suggests less. But it had no analysts' forecasts, which set much of
today's target, so it isn't a fair test of that number.

## Known limitations

- Companies that were taken over or went bankrupt are mostly missing. This flatters risky companies, and may be why
  financial health looks harmful.
- Large US companies only, in years when expensive growth shares did best.
- 13 years are only 13 separate 12-month periods, so a small effect can't be ruled out.
- This was a one-off study, and its scripts aren't in the repository.
