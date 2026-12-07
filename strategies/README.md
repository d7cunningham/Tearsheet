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
| `long_only_factor.py` | `Strategy`: ridge regression and an optimizer, on the S&P 500 of each month | SPY and 603 past and present members, their SEC financials, and the list of members (`tearsheet score update`) |

These are examples of the API, not investment ideas. `long_only_factor.py` is a port of a
strategy first written on QuantConnect, and its docstring lists how it differs from the original.

Strategy code can read files on this computer, so only run code you trust, and never put API
keys in this directory.
