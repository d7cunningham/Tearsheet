# Tearsheet

A backtesting engine and an equity research platform that share the same point-in-time
data. In quant finance, a tearsheet summarises a strategy; in equity research, it
summarises a company. This project produces both.

> **Status: early development.** The project skeleton is in place. The data layer is next.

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
- Free data mostly lacks delisted companies, so backtests over broad universes will carry
  survivorship bias. Results will say so where it applies.
