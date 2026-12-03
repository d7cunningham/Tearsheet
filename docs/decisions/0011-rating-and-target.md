# 11. Rating, price target and news sentiment

Status: accepted, 2026-12-03. Replaces the score of [note 10](0010-investibility-score.md) in company
reports, and the sentiment of [note 9](0009-sentiment.md).

## Why

A score against the whole S&P 500 needed a download of an hour or two, and didn't say what a share
should be worth. A report now works for one ticker at a time and answers what a sell-side
note answers: the rating, the target, and how they were reached.

## Decisions

**The specification said no AI in the report or the score. That changed on request, for one component.**
Claude labels headlines and summarises them. It sets no weight, target or rating. Fixed
code turns the labels into a score, each headline is linked, and points without a source
are dropped. The component has 10% of the weight, so it can move the score by at most 5 points from
neutral.

**Seven components with fixed weights:** valuation 30%, growth 15%, quality 15%, financial health 10%,
momentum 10%, analysts 10% and news sentiment 10%. Valuation counts most because a rating is about the
share and not only the company. Analysts and news count little because they mostly follow the price.

**Valuation is the expected return against the required one.** 50 points means that the target and the
dividend give exactly the cost of equity. Each percentage point more or less moves it by two.

**Other components are percentiles among similar companies,** about ten of them, by industry and
then size. They can be changed in the Valuation tab.

**The target averages three methods,** each worked out for twelve months from now:

| Method | Weight |
|---|---|
| Its own five-year median P/E (or P/S) on the growth that analysts expect | 60% |
| Multiples of similar companies, on next year's earnings where known | 15% |
| Cash flow model, base case | 25% |

The company's own history counts most. It compares the company with itself, and analysts also mostly put a multiple on
expected earnings. Similar companies count least because they are often a poor match: Apple is compared with Dell and HP. The
cash flow model is a check that doesn't depend on past prices. The weights were 35%, 35% and 30% at first.

A method that can't be used passes its weight to the others, in proportion. So similar companies get 20% for a
bank, which has no cash flow model, and more if the company's own history is missing. Wall Street's targets aren't used, so that the
two can be compared.

**Half of the gap closes in a year.** Prices rarely move all the way to an estimate, and the market may know
something the model doesn't.

**The cut-offs are 60 and 40.** An Outperform also needs a positive expected return, and an Underperform
one below the cost of equity. Otherwise it is held back to Peer Perform, and the report says so.

**Missing isn't zero.** A component without data passes its weight to the others. Below 60% of the
weight there is no rating.

**The news score:** labels count from -2 to 2, and half as much every two weeks. Three neutral
headlines are added, so that a few can't move it far. Fewer than three about the company give no score.
Only the company's name, ticker and the headlines are sent.

**The cheapest model is enough for labelling.** Claude Haiku 5.5 at low effort cost $0.0014 each for Apple and Crocs,
with 40 headlines, about 6,000 tokens in and 1,600 out. Medium effort gave nearly the same labels. Asked to label only
relevant items, the model first labelled all 40, so it now lists the relevant ones before labelling them. A reading is
used again for a day, or for as long as the headlines stay the same. Batches would halve the price, but can take up to a day.

## Sources

- Yahoo Finance for analysts' ratings, targets, estimates, short interest and headlines.
- ApeWisdom for how often Reddit mentions a share. This is shown but not scored, because it measures attention
  and not opinion.
- Stocktwits refuses automated requests, so it isn't used. Full research notes are only for the
  banks' clients.

## Known limitations

- **Neither the weights nor the target have been tested on the past.** Free sources don't have past estimates
  and headlines. The score of note 10 shares many measures and didn't predict returns.
- A company near a cut-off can change its rating because of one component. The score is always shown.
- **The company's own history assumes that the share returns to its usual multiple.** For companies that used to be valued
  much higher, such as Etsy and Nvidia, that gives very high values, and with 60% of the weight a high target.
- When the methods disagree widely, the target means little. The report warns if the highest is over
  2.5 times the lowest.
- A model can misread a headline, and its labels can differ slightly between runs.
- Only companies that file a 10-K are covered.
