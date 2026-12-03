# 8. Company reports and filing analysis

Status: accepted, 2026-12-03

## Decisions

**A report is a dated snapshot.** Opening one never downloads or recalculates anything. Refreshing
replaces it. Your thesis, peers and assumptions are in a separate file and survive.

**The cash flow model** forecasts free cash flow to the firm for ten years. The first version was too low: over 118
companies, the middle value was 72% of the share price. Its arithmetic was right, but its assumptions weren't what
analysts use. These changed, each for its own reason and not to match prices:

| Part | First version | Now |
|---|---|---|
| Growth | Last three years | Analysts' forecasts for two years, then the average of those and the past until year five, at most 20% (10% above $50 billion of revenue) |
| Margin | Average of three years | Middle between that and the latest, before one-off charges |
| Investment | Same share of revenue throughout | Falls to what replaces wear and pays for growth, and never less than that |
| Acquired intangibles | Written off forever | The cost ends, as it isn't repeated |
| Missing investment | Counted as zero | What wears out, plus long-run growth |
| Discounting | End of each year | Middle of each year |
| After year ten | Growing perpetuity | Average of that and an EV/EBITDA multiple: the median of similar companies, from 6 to 16 |
| Equity premium | 5% | 4.5%, between Kroll (5.0%) and Damodaran (4.1%), both September 2026 |
| Beta | Two years | Five years of weekly returns, moved a third towards one (Blume, 1975) |
| Cost of debt | At least the Treasury yield | At least one point above it |

| Over 118 companies, 3 December 2026 | First version | Now |
|---|---|---|
| Middle value, relative to the price | 72% | 92% |
| Within 30% of the price | 37% | 49% |
| Within 50% of the price | 53% | 69% |
| More than twice the price | 8% | 3% |
| Negative | 8% | 2% |

The inputs were compared with Yahoo's for 132 companies. The middle ratio was 1.00 for revenue, EBITDA (0.99), operating
cash flow and shares. Debt is often lower here, because leases are left out.

**Being close to the price isn't the goal.** A model that always agreed with it would say nothing. Expensive companies
still come out far below it: Apple at 60%, Costco and Coca-Cola at just over 40%. For Apple that is $211, and a
[model by the University of Iowa](https://henryfund.tippie.uiowa.edu/sites/henryfund.tippie.uiowa.edu/files/2025-11/f25_AAPL.pdf)
gave $206 a year earlier. Companies with losses, such as Rivian, get a negative value, which the target leaves out.

**The exit multiple brings the market in.** So the model depends partly on what similar companies are worth today. Half of
the value after year ten still doesn't.

**The bear and bull cases** move growth and margin by as much as they have varied at this company, the discount rate by a
point and the exit multiple by two.

**Implied growth turns the model around.** It finds the growth that would justify today's price, which
is often easier to judge than a value.

**The Excel export is a working model.** Its formulas lead from the discount rate to the value, the price target and the
rating. Every formula is stored with its result, and the tests have an independent program calculate all of them again.
Inputs are blue, formulas black and links to other sheets green, as is usual in banks.

**Banks, insurers and property trusts get no cash flow model.** Borrowing is part of how they operate. They are
compared on P/E and P/B.

**Peers come from SEC industry codes, then size.** The codes are free and cover everyone, but are old
and broad. Apple's peers include Dell and Super Micro. That is why they can be changed. Sectors
follow the Fama-French 12 industries, which are published and based on the same codes.

**Implied prices use the middle half of the peers,** from the 25th to the 75th percentile. Averages
are pulled around by one company with hardly any profit.

**Revenue breakdowns must add up.** Companies report groups next to their members, such as Products
next to iPhone. The most detailed set that adds up to total revenue is used, and otherwise none.

**Wording is compared with the same report a year earlier,** as in Cohen, Malloy and Nguyen,
"Lazy Prices" (2020). Paragraphs where only numbers changed are left out. Similarity is the cosine
of word counts, one of the paper's measures. It is nearly always above 95%, so the changes themselves
are more useful.

**Insider trades are open-market purchases and sales only.** Grants, option exercises and shares
withheld for tax aren't decisions about the price. Sales under a plan made in advance are shown
separately.

**Fund holdings come from the SEC's quarterly 13F files.** They identify shares by CUSIP, which has
no free directory, so the codes are taken from the SEC's lists of failed deliveries. A company can
have had several codes, and they are added up. Changes only count managers that reported for both
quarters. Otherwise a missing report looks like a large purchase or sale.

**Earnings quality checks have fixed thresholds,** stated next to each result. A flag is a reason to
read the notes.

## Checked against outside figures

- Berkshire Hathaway's stake in Coca-Cola comes out at 9.3%, as published.
- Apple's product and segment revenue adds up to its reported total.

## Known limitations

- **Revenue can still be wrong in single years.** A total that is less than half of another sales figure in the same report is
  ignored. An error that is smaller, or that was filed in a different report, stays: BlackRock from 2021 to 2024, Emerson in 2021 and 2022.

- Needs a 10-K. Funds and most foreign companies have none.
- A few companies only report shares per class, and can't be covered: Berkshire Hathaway, Visa,
  Constellation Brands, Coca-Cola Consolidated and Sunoco were found so far.
- Debt leaves out leases. Interest isn't always reported, and then the cost of debt is estimated.
- Share counts don't include options beyond the diluted average.
- Values are in today's prices, with no mid-year adjustment.
- Some filings have an unusual layout. JPMorgan's 10-Q isn't compared, and for Exxon and JPMorgan the
  management discussion runs on into the notes.
- Some companies have no revenue breakdown that can be read, such as Exxon and Netflix.
- Insider trades cover at most the latest 150 filings.
- Managers sometimes split or rename themselves, which looks like a new report without an earlier one.
