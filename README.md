# Tearsheet

A backtesting engine and an equity research platform that share the same point-in-time
data. In quant finance, a tearsheet summarises a strategy; in equity research, it
summarises a company. This project produces both.

> **Status: in development.** Sector reports aren't built yet. See the
> [changelog](CHANGELOG.md).

![The home page, with the backtester on the left and company reports on the right](docs/images/home.png)

## What it does

- **Algorithm backtester:** write a trading strategy in Python and run it on years of real prices, with
  realistic costs and protection against look-ahead bias. Every run is checked for luck and overfitting.
  Then test it on data it has never seen, and forward-test it from today.
- **Equity research report:** enter a ticker and get a report like a sell-side note: a rating (Outperform,
  Peer Perform or Underperform), a 12-month price target, what Wall Street says, news sentiment, valuation,
  financials and filings.

## Run it

With Docker:

```sh
docker compose up --build
```

Then open <http://localhost:8080>.

For development, you need [uv](https://docs.astral.sh/uv/) and Node 24 or later:

```sh
make setup
make api     # http://localhost:8000/api/docs
make web     # http://localhost:5173, in a second terminal
make check   # formatting, linting, types, tests and frontend build
```

## Run a backtest

Open <http://localhost:8080/backtester>, choose a strategy and press **Backtest**. If it needs data
that isn't stored yet, the page offers to download it.

![The strategy editor with a finished backtest below the code](docs/images/editor.png)

The same thing from the command line:

```sh
make data TICKERS="SPY"
make backtest STRATEGY=sector_momentum ARGS="--start 2005-01-01"
```

This prints a summary and saves the same report. Reports include drawdowns,
monthly returns, trades, and a regression on the Fama-French factors plus momentum.

Prices come from Yahoo Finance and are cached in `storage/`. Backtests read only the cache.

Company financials come from the SEC, which requires a contact. Copy `.env.example` to `.env`
and set `TEARSHEET_SEC_USER_AGENT`. Then you can see what was known about a company on any
date:

```sh
make data TICKERS="AAPL"
cd backend && uv run tearsheet financials AAPL --as-of 2015-01-28
```

A strategy is a short Python class:

```python
from tearsheet.engine.strategy import Strategy


class SectorMomentum(Strategy):
    universe = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]
    schedule = "monthly"
    warmup = 252

    def on_bar(self, data, portfolio):
        close = data.history("close", 253)
        momentum = (close.iloc[-22] / close.iloc[0] - 1).dropna()
        portfolio.set_weights({ticker: 1 / 3 for ticker in momentum.nlargest(3).index})
```

More examples are in [strategies](strategies).

### Robustness

It is easy to find a strategy that worked in the past by trying enough of them. So every backtest also
runs these checks:

| Check | What it measures |
|---|---|
| Walk-forward analysis | Performance when parameters are chosen on past data only |
| Bootstrap simulation | The range of outcomes across 2,000 resampled histories, and how often it beats SPY |
| Probabilistic Sharpe ratio | Confidence that the true Sharpe ratio is above zero, and above SPY's |
| Trading costs | The same strategy if each trade cost between 0 and 50 basis points |

![The robustness part of a backtest](docs/images/robustness.png)

To give walk-forward something to choose between, add a grid of values for any class attribute:

```python
    lookback = 252
    grid = {"lookback": [63, 126, 189, 252]}
```

### Out-of-sample test

Backtests never include data from 1 January 2025 on. When a strategy is finished, the **Out-of-sample**
tab of its report runs it there and compares the two. Every such run is logged, because the period
only counts as unseen once. The [design notes](docs/decisions/0006-validation.md) explain the methods
and their limits.

### Forward test

**Start forward test** on a report freezes its code and settings. After every market close the app
downloads new prices and logs what the strategy decides. Orders fill at the first market open after
they were logged, so a decision made late also trades late.

Each log entry contains the hash of the one before, so an edited record is noticed and no longer
shown as a result. The app has to be running to make decisions. If it was off, it catches up and
marks those days as late.

## Create a company report

Company reports need the SEC contact described above. Open <http://localhost:8080/research> and enter
a company's name or ticker. Any US-listed company that files a 10-K works, in the S&P 500 or not. A new one takes a
minute or so, because similar companies are downloaded too.

![A company report: rating, price target and the components behind them](docs/images/company.png)

| Tab | Contents |
|---|---|
| Report | Rating, target, summary, strengths and weaknesses, every estimate of value on one scale |
| Valuation | How the target was reached, a cash flow model with editable assumptions, comparable companies |
| Street and sentiment | Analysts' ratings, targets, estimates and latest changes by firm, news sentiment, short interest |
| Financials | Ten years of results, revenue by segment, product and region, comparison with similar companies |
| Filings | Wording changes in the latest 10-K and 10-Q, insider trades, fund holdings, earnings quality |
| Notes | Your own thesis, which a refresh keeps |

### Excel export

**Export to Excel** on a report downloads it as a workbook: summary, price target, cash flow model, comparable companies,
financials, segments, analysts, news, rating and filings. The formulas are live. Choose another case or change an assumption,
and the value, the target and the rating follow.

### Rating

Seven components are scored from 0 to 100, where 50 is a typical similar company. 60 and up is
Outperform, and 40 and below is Underperform.

| Component | Weight |
|---|---|
| Valuation: return to the price target against the return investors should require | 30% |
| Growth | 15% |
| Quality of profits | 15% |
| Financial health | 10% |
| Momentum | 10% |
| Wall Street analysts | 10% |
| News sentiment, read by AI | 10% |

The **price target** combines the company's own usual multiple (40%), a cash flow model (25%), the multiples of
similar companies (15%), Wall Street's average target (15%) and news sentiment (5%). It assumes that half of the gap to that value closes within a year.

**The weights are a judgement, and the rating didn't predict returns.** It was rebuilt for the S&P 500 from 2012 to 2024, without analysts and
news, and none of [5,000 other sets of weights](docs/decisions/0012-rating-simulations.md) did reliably better. Read
the rating as a structured summary and not as a forecast. The
[design notes](docs/decisions/0011-rating-and-target.md) have every rule.

### AI

Claude reads up to 40 recent headlines, picks those about the company and labels them from very negative to very
positive. A
fixed rule turns the labels into the score, and the report links to every headline.

Claude also writes the reasons for the rating and the target from the report's figures, and code removes sentences that don't match
them. Nothing else uses AI. Both are optional and cost about $0.003 per report together with Claude Haiku 5.5, the default: set
`ANTHROPIC_API_KEY` in `.env`. Without a key, its weight goes to the other components and methods.

![Wall Street's ratings, targets and estimates](docs/images/street.png)

![Wording changes between two annual reports](docs/images/wording.png)

Fund holdings are a separate 200 MB download, started with a button on the Filings tab. The
[design notes](docs/decisions/0008-company-reports.md) explain the methods.

## Speed

The same strategies in Tearsheet and [backtrader](https://www.backtrader.com), with every daily
account value matching to about 15 digits:

| Strategy | Stocks x days | backtrader | Tearsheet | Speed-up |
|---|---|---|---|---|
| Moving average crossover, bar by bar | 1 x 5,040 | 0.15s | 0.049s | 3x |
| Monthly momentum, bar by bar | 50 x 2,520 | 2.56s | 0.020s | 127x |
| Monthly momentum, bar by bar | 500 x 2,520 | 26.67s | 0.099s | 270x |

Measured on an Apple M3 Pro with Python 3.13.18 and backtrader 1.9.78.123, taking the median of
3 backtrader and 9 Tearsheet runs. Startup and data loading are excluded. Reproduce it with
`make benchmark`, and see the [method and caveats](docs/decisions/0004-strategy-report.md#benchmark-method).

## Layout

| Path | Contents |
|---|---|
| `backend/src/tearsheet/data` | Data providers, local cache, point-in-time lookups |
| `backend/src/tearsheet/engine` | Backtest engines, execution and cost models |
| `backend/src/tearsheet/analytics` | Metrics, factor attribution, robustness checks |
| `backend/src/tearsheet/research` | Valuation, price target, rating, peers, filing analysis |
| `backend/src/tearsheet/api` | FastAPI routes |
| `frontend` | React and TypeScript app |
| `docs/decisions` | Design decisions and the reasons for them |

## Known limitations

- US stocks only.
- Free data mostly lacks delisted companies, so backtests on individual stocks carry
  survivorship bias.
- Daily bars only, with no limit or stop orders.
- Company reports cover companies that file a 10-K, so not funds or most foreign companies. Banks,
  insurers and property trusts get no cash flow model. A few companies with several share classes,
  such as Berkshire Hathaway and Visa, can't be covered.
- Analysts' figures come from Yahoo Finance, which can be late or wrong. Their research notes are only
  for the banks' clients.
- Strategy code isn't sandboxed from your files or network. Only run code you trust, and don't put
  the app on the internet.
- More detail: [data](docs/decisions/0002-data-layer.md),
  [engine](docs/decisions/0003-backtest-engine.md),
  [browser](docs/decisions/0005-browser-backtests.md),
  [robustness](docs/decisions/0006-validation.md),
  [forward tests](docs/decisions/0007-forward-tests.md),
  [company reports](docs/decisions/0008-company-reports.md) and
  [the rating](docs/decisions/0011-rating-and-target.md).
