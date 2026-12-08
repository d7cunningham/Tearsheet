# Tearsheet

Tearsheet writes equity research reports on US companies and backtests trading strategies. It runs on your own computer and uses only free data.

I built it to fix two things that kept slowing me down. The first was researching companies. A first report from a sell-side analyst brings together the filings, a valuation model, comparable companies, Wall Street's views and the news, and it can take weeks to write, even though nearly all of that information is public. I wanted a report like that for any US company, starting from nothing but its ticker.

The second was testing trading ideas. The free backtesters I tried were slow, or made it easy to fool myself: trades that could see tomorrow's prices, bankrupt companies quietly missing from the data, no trading costs, and Sharpe ratios that turned out to be luck. I wanted to write a strategy in a few lines of Python, run it over decades of prices in seconds, and find out honestly whether it would hold up.

The name comes from finance, where a tearsheet is a one-page summary of a strategy or a company.

[Watch the demo on YouTube](https://youtu.be/dZ8w6LCKu3E): a new report on Amazon, how its price target is set, and a backtest.

[![The home page, with the backtester and company research side by side. Click to watch the demo.](docs/images/home.png)](https://youtu.be/dZ8w6LCKu3E)

## The research report

Type in a company's name or ticker and you get a note like the ones banks write. It has a rating (Outperform, Peer Perform or Underperform) and a 12-month price target with every step shown. Behind those are a cash flow model you can edit, comparable companies, what Wall Street says, and an analysis of the company's filings and news. The whole report exports to Excel with live formulas.

![A company report: rating, price target and the reasons for them](docs/images/company.png)

## The backtester

You write a strategy in Python in the browser and run it on real prices. Every backtest pays realistic trading costs and is checked for luck and overfitting, with a one-line verdict at the top of the report. When a strategy is finished, you can test it once on recent data it has never seen, then paper-trade it from today.

![The strategy editor with a finished backtest below the code](docs/images/editor.png)

![A backtest report: account value against SPY and the validation verdict](docs/images/backtest.png)

## Quick start

```sh
cp .env.example .env     # add an SEC contact (required for financials) and, optionally, an Anthropic key
docker compose up --build
```

Open <http://localhost:8080>. The Guide tab explains how everything works. Data is downloaded when a page first needs it and stored in `storage/`.

## How the research report works

Each company gets a score from 0 to 100, built from seven components that are each measured against similar companies: valuation, growth, quality, financial health, momentum, analysts and news sentiment. A score of 60 or more is Outperform, and 40 or less is Underperform.

The price target blends five estimates of what a share will be worth in a year: the company's usual multiple, a cash flow model, similar companies' multiples, Wall Street's average target and news sentiment. It then assumes the price closes half of the gap to that value within the year.

Claude Haiku labels recent headlines and writes the short reasons for the rating, and code checks every sentence against the report's figures before it's shown. That costs about $0.002 a report, and reports still work without an API key.

I also tested whether the rating predicts returns. Rebuilt for the S&P 500 from 2012 to 2024, it didn't, and none of [5,000 other sets of weights](docs/decisions/0012-rating-simulations.md) did reliably better. Read it as a structured summary of a company rather than a forecast.

## How the backtester avoids the usual mistakes

| Pitfall | What Tearsheet does |
|---|---|
| Look-ahead bias | Orders fill on a later bar, and bar-by-bar strategies only see the past. Signal strategies are re-run on cut-off and altered futures, and rejected if any past decision changes. |
| Restated financials | SEC figures count from the day after they were filed, as first reported. |
| Survivorship bias | `universe = ["sp500"]` trades the S&P 500 as it was on each day. A comparison with the same tickers held equally shows how much a result owes to picking them. |
| Costs | Spread, slippage, market impact, commissions and borrowing, plus the result at 0–50 bp per trade. |
| Overfitting | Walk-forward analysis, a bootstrap of 2,000 resampled histories, and a probabilistic Sharpe ratio next to the number of versions tried. |
| Peeking at the test set | Data from 2025 on is locked. Every out-of-sample run is logged, because the period only counts as unseen once. |
| A wrong engine | A separate simulator and backtrader give the same account value every day, to about 15 digits. |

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

Strategies can import numpy, pandas, SciPy, scikit-learn and CVXPY. [strategies](strategies) has more examples, and [porting from QuantConnect](docs/porting-from-quantconnect.md) explains how to bring a strategy across.

## Speed

The same strategies in both engines, bar by bar, with the same daily account values:

| Strategy | Stocks x days | backtrader | Tearsheet | Speed-up |
|---|---|---|---|---|
| Moving average crossover | 1 x 5,040 | 0.15s | 0.049s | 3x |
| Monthly momentum | 50 x 2,520 | 2.56s | 0.020s | 127x |
| Monthly momentum | 500 x 2,520 | 26.67s | 0.099s | 270x |

These were measured on an Apple M3 Pro, excluding startup. Run `make benchmark` to reproduce them, and see the [method](docs/decisions/0004-strategy-report.md#benchmark-method).

## Development

You need [uv](https://docs.astral.sh/uv/) and Node 24 or later:

```sh
make setup
make api     # http://localhost:8000/api/docs
make web     # http://localhost:5173
make check   # formatting, linting, types and about 650 tests
```

| Path | Contents |
|---|---|
| `backend/src/tearsheet/engine` | Backtest engine, compiled with Numba, plus costs and the strategy sandbox |
| `backend/src/tearsheet/data` | Yahoo Finance and SEC EDGAR clients, local cache, point-in-time lookups |
| `backend/src/tearsheet/analytics` | Metrics, factor attribution, robustness checks |
| `backend/src/tearsheet/research` | Valuation, price target, rating, peers, filing analysis |
| `frontend` | React and TypeScript app |
| `docs/decisions` | Design decisions and the reasons for them |

## Limitations

- US stocks, daily bars and market orders only.
- Free data lacks most delisted companies, so some survivorship bias remains.
- Banks, insurers and property trusts get no cash flow model. Funds, most foreign companies and a few companies with several share classes can't have a report.
- Strategy code runs in its own process but can still read your files. Only run code you trust, and don't put the app on the internet.

Design notes: [data](docs/decisions/0002-data-layer.md), [engine](docs/decisions/0003-backtest-engine.md), [validation](docs/decisions/0006-validation.md), [forward tests](docs/decisions/0007-forward-tests.md), [company reports](docs/decisions/0008-company-reports.md), [rating](docs/decisions/0011-rating-and-target.md).
