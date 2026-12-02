# Strategies

Each file defines one strategy class. Open them at <http://localhost:8080/strategies>, or run one from
the project root:

```sh
make data TICKERS="SPY"
make backtest STRATEGY=trend_spy ARGS="--start 2005-01-01"
```

| File | Style | Needs |
|---|---|---|
| `trend_spy.py` | `SignalStrategy`: all weights at once | SPY |
| `sector_momentum.py` | `Strategy`: monthly rebalance | XLB XLE XLF XLI XLK XLP XLU XLV XLY |
| `earnings_yield.py` | `Strategy` using SEC financials | 15 large companies, and an SEC contact in `.env` |

These are examples of the API, not investment ideas.

Strategy code can read files on this computer, so only run code you trust, and never put API
keys in this directory.
