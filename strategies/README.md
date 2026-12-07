# Strategies

Each file defines one strategy class. Open them at <http://localhost:8080/strategies>, or run one from
the project root:

```sh
make data TICKERS="SPY"
make backtest STRATEGY=sector_momentum ARGS="--start 2005-01-01"
```

| File | Style | Needs |
|---|---|---|
| `sector_momentum.py` | `Strategy`: monthly rebalance | XLB XLE XLF XLI XLK XLP XLU XLV XLY |
| `earnings_yield.py` | `Strategy` using SEC financials | 15 large companies, and an SEC contact in `.env` |

`universe = ["sp500"]` stands for every company in the S&P 500 during the backtest, and adds
`sp500_member` so a strategy can tell which were in it on each day. It needs the list of members
first: `cd backend && uv run tearsheet members update`, or with Docker,
`docker compose exec api tearsheet members update`. Strategies can import numpy,
pandas, SciPy, scikit-learn and CVXPY. Porting from QuantConnect is covered in
[docs/porting-from-quantconnect.md](../docs/porting-from-quantconnect.md).

These are examples of the API, not investment ideas.

Strategy code can read files on this computer, so only run code you trust, and never put API
keys in this directory.
