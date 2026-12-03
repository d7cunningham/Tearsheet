# 8. Company reports and filing analysis

Status: accepted, 2026-12-03

## Decisions

**A report is a dated snapshot.** Opening one never downloads or recalculates anything. Refreshing
replaces it. Your thesis, peers and assumptions are in a separate file and survive.

**The cash flow model** forecasts free cash flow to the firm for ten years. Growth holds for five
years and then falls in a straight line to its long-run rate. The margin reaches its target in year
five. By year ten, depreciation is at the level that keeps property in proportion to revenue, so
growth after that has to be paid for. Without this, a company investing heavily today looks as if
it could stop investing and keep growing.

**The defaults are mechanical:** three-year averages of the company's own growth, margin and
investment, within limits. They are a starting point to disagree with. The bear and bull cases move
growth and margin by as much as they have varied at this company, and the discount rate by a point.

**The discount rate** uses the 10-year Treasury yield, an assumed 5% equity premium, and beta from two
years of weekly returns moved a third towards one (Blume, 1975). The premium is a judgement that
nobody can measure well, which is why the rate can be changed.

**Implied growth turns the model around.** It finds the growth that would justify today's price, which
is often easier to judge than a value.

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
