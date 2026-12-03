# 11. Rating, price target and news sentiment

Status: accepted, 2026-12-03. Replaces the score of [note 10](0010-investibility-score.md) in company
reports, and the sentiment of [note 9](0009-sentiment.md).

## Why

A score against the whole S&P 500 needed a download of an hour or two, and didn't say what a share
should be worth. A report now works for one ticker at a time and answers what a sell-side
note answers: the rating, the target, and how they were reached.

## Decisions

**The specification said no AI in the report or the score. That changed on request, for the news and for the written reasons.**
Claude labels headlines and summarises them. It sets no weight, target or rating itself. Fixed
code turns the labels into a score, each headline is linked, and points without a source
are dropped. The component has 10% of the weight, so it can move the score by at most 5 points from
neutral. It also has 5% of the price target, which adds about 0.3 points at most.

**Seven components with fixed weights:** valuation 30%, growth 15%, quality 15%, financial health 10%,
momentum 10%, analysts 10% and news sentiment 10%. Valuation counts most because a rating is about the
share and not only the company. Analysts and news count little because they mostly follow the price.

**Valuation is the expected return against the required one.** 50 points means that the target and the
dividend give exactly the cost of equity. Each percentage point more or less moves it by two.

**Other components are percentiles among similar companies,** about ten of them, by industry and
then size. They can be changed in the Valuation tab.

**The target averages three valuations and two opinions,** each worked out for twelve months from now:

| Method | Weight |
|---|---|
| Its usual 5-year P/E (or P/S): the median of five years, on the growth that analysts expect | 40% |
| Cash flow model, base case | 25% |
| Multiples of similar companies, on next year's earnings where known | 15% |
| Wall Street's average target, from at least three analysts | 15% |
| News sentiment | 5% |

- **Its usual multiple** counts most, because it compares the company with itself. The multiple moves by at most half of
  today's. Without that limit, shares that were once valued far higher got extreme targets, such as Etsy and Nvidia.
- **Similar companies** are often a poor match: Apple is compared with Dell and HP.
- **The cash flow model** depends least on what the market pays, though its exit multiple does.
- **News** has no price of its own. The score moves the price expected in a year by up to 20% either way, so it can move the
  target by about 0.5% at most.

If a valuation can't be used, the other valuations share its weight, and a missing opinion's weight goes to them too.
So opinions never count for more than 20%, and there is no target from opinions alone.

The weights were 35%, 35% and 30% at first, without opinions, then 60%, 15% and 25%.

**The rating score isn't part of the target.** The target already decides 30% of the score, so each would depend on the
other. An earlier version of the score also didn't predict returns ([note 10](0010-investibility-score.md)).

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

**Claude also writes why the rating and the target are what they are.** It gets the report's figures as plain facts, with
each component and method marked as raising or lowering the result, so it never has to calculate. The first version
wrote free text, and code checked its numbers. The numbers were right, but it said that a method below the price "pulls the
target up". So each sentence now comes with its subject and its effect, and code compares both with the report. It drops a sentence if
those or a number are wrong, or if it sounds like advice. This can't catch every wrong phrase.
Real reports took 1,900 to 2,300 tokens in and 500 to 2,500 out, about $0.0005 to $0.0015 each. The same facts are never paid for twice.

## Sources

- Yahoo Finance for analysts' ratings, targets, estimates, short interest and headlines.
- ApeWisdom for how often Reddit mentions a share. This is shown but not scored, because it measures attention
  and not opinion.
- Stocktwits refuses automated requests, so it isn't used. Full research notes are only for the
  banks' clients.

## Known limitations

- **Neither the rating nor the target predicted returns** when the parts with a history were tested on 2012 to 2024, and no other
  weights did reliably better ([note 12](0012-rating-simulations.md)). Analysts and news couldn't be tested.
- A company near a cut-off can change its rating because of one component. The score is always shown.
- **The company's own history assumes that the share returns towards its usual multiple.** The limit reduces the
  damage when it doesn't.
- **Analysts and news count twice:** in the target and as components of the score. The target is also no longer
  independent of Wall Street's, so the two being close says less than it did.
- When the methods disagree widely, the target means little. The report warns if the highest is over
  2.5 times the lowest.
- A model can misread a headline, and its labels can differ slightly between runs.
- Only companies that file a 10-K are covered.
