# Tearsheet

A backtesting engine and an equity research platform that share the same point-in-time
data. In quant finance, a tearsheet summarises a strategy; in equity research, it
summarises a company. This project produces both.

> **Status: early development.** The data layer and backtest engine work from the command
> line. The web app is still a shell. See the [changelog](CHANGELOG.md).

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

```sh
make data TICKERS="SPY"
make backtest STRATEGY=trend_spy ARGS="--start 2005-01-01"
```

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
- More detail: [data](docs/decisions/0002-data-layer.md) and
  [engine](docs/decisions/0003-backtest-engine.md).
