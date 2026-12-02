# 2. Data layer

Status: accepted, 2026-12-02

## Decisions

**Store prices as traded, and derive adjusted prices.** Yahoo's prices are split-adjusted
even when "unadjusted" is requested. It shows Apple at $23.06 on 6 June 2014, when it traded
at $645.57. Multiplying that by the share count in Apple's filings would understate its
market cap 28 times. Ingestion multiplies later splits back in, so stored prices match what
traded and don't change when a company splits its stock.

**Financials become usable the day after they are filed.** Filing dates have no time of day,
and many reports arrive after the close. Apple's results for the December 2014 quarter were
filed on 28 January 2015, so a backtest first sees them on the 29th. This is sometimes a day
late and never a day early.

**Keep every version of every number.** A company's restated 2022 profit appears alongside
the original, each with its own filing date. Lookups use the version that was public then.

**Trailing twelve months = last fiscal year + this year to date - the same part of last
year.** Cash flow statements in 10-Qs only give year-to-date figures, so adding up four
quarters doesn't work for them.

**Adjust share counts for splits after the filing date.** Filings made after a split normally
give post-split counts, even when the count is dated before it, as Netflix's did in July 2015.
Yahoo also records some spin-offs as splits, such as 2.0842-for-1 for Abbott. Only simple ratios
like 4-for-1 or 3-for-2 change the share count.

**Check share counts against each other.** Filings contain typing errors, some by a factor of a
thousand or more. A count is used only if another one (cover page, balance sheet, diluted average
or the previous cover page) is within 1.8 times of it. If none agree, the answer is blank. A
company that reports only one count is taken at its word.

**Join filing histories when a company changes its SEC number.** A reorganisation under a new
parent gives the ticker a new company number and leaves earlier filings under the old one.
The SEC publishes no machine-readable link, so `successions.py` lists known cases, each
checked by hand. Unknown cases are caught by a warning when filings start years after prices.

**Refresh the whole price history each time.** Yahoo sends it in one request anyway, and
corrections get picked up. A new history that has lost more than 1% of its bars is refused.

**Parquet files, queried with DuckDB, with no database file.** One file per ticker or company
means updates are atomic and can't block each other.

## Known limitations

- **Survivorship bias.** Yahoo drops most delisted companies, and the SEC's ticker list only
  covers current ones. Any backtest on a hand-picked list of today's companies is flattered
  by this.
- Linde's filings before its 2018 merger aren't joined, because the new entity filed as an
  empty shell while the old one was still reporting.
- A ticker reused by a different company isn't detected.
- Companies with several share classes are valued as if every share traded at the price of
  the chosen ticker. This is close for Alphabet and wrong for Berkshire Hathaway's B shares.
- Visa has no usable share count, so it has no market cap. Berkshire's B shares rarely have one.
- Honeywell's market cap may be wrong for a few weeks around its June 2026 spin-off and reverse
  split.
- XBRL data starts around 2009 to 2011, depending on the company.
- The tag list covers common cases. Banks and insurers still have gaps, such as Wells
  Fargo's revenue.
