# Tearsheet

A backtesting engine and an equity research platform that share the same point-in-time
data. In quant finance, a tearsheet summarises a strategy; in equity research, it
summarises a company. This project produces both.

> **Status: early development.** You can write, backtest and validate strategies in the
> web app. The research side isn't built yet. See the
> [changelog](CHANGELOG.md).

![The strategy editor with a finished backtest below the code](docs/images/editor.png)

## What it will do

- **Quant:** backtest Python strategies with realistic costs and structural protection
  against look-ahead bias, then forward-test them on new data.
- **Research:** turn a US stock ticker into a structured report covering valuation,
  business breakdown, filing analysis and a transparent investibility score.
- **The link between them:** the score is computed point-in-time, so the engine can test
  whether it would have predicted returns.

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

Open <http://localhost:8080/strategies>, choose a strategy and press **Backtest**. If it needs data
that isn't stored yet, the page offers to download it.

![A strategy report: account value against SPY on a log scale](docs/images/report.png)

The same thing from the command line:

```sh
make data TICKERS="SPY"
make backtest STRATEGY=trend_spy ARGS="--start 2005-01-01"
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

## Validate a strategy

It is easy to find a strategy that worked in the past by trying enough of them. **Validate** in the
editor, or `make validate STRATEGY=sector_momentum`, runs these checks:

| Check | What it measures |
|---|---|
| Walk-forward analysis | Performance when parameters are chosen on past data only |
| Bootstrap simulation | The range of outcomes across 2,000 resampled histories, and how often it beats SPY |
| Deflated Sharpe ratio | Confidence in the Sharpe ratio, given how many versions were tried |
| Holdout test | Performance on a final period that nothing else uses |

![A validation report](docs/images/validation.png)

To give walk-forward something to choose between, add a grid of values for any class attribute:

```python
    lookback = 252
    grid = {"lookback": [63, 126, 189, 252]}
```

Data from 1 January 2025 on is the holdout. Backtests never include it, and every deliberate look
is logged. The [design notes](docs/decisions/0006-validation.md) explain the methods and their limits.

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
| `backend/src/tearsheet/analytics` | Metrics, factor attribution, validation |
| `backend/src/tearsheet/research` | Valuation, filings, sentiment, score |
| `backend/src/tearsheet/api` | FastAPI routes |
| `frontend` | React and TypeScript app |
| `docs/decisions` | Design decisions and the reasons for them |

## Known limitations

- US stocks only.
- Free data mostly lacks delisted companies, so backtests on individual stocks carry
  survivorship bias.
- Daily bars only, with no limit or stop orders.
- Strategy code isn't sandboxed from your files or network. Only run code you trust, and don't put
  the app on the internet.
- More detail: [data](docs/decisions/0002-data-layer.md),
  [engine](docs/decisions/0003-backtest-engine.md),
  [browser](docs/decisions/0005-browser-backtests.md) and
  [validation](docs/decisions/0006-validation.md).
