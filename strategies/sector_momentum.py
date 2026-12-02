"""Each month, hold the three US sector ETFs with the best 12-month return.

The most recent month is skipped, as is usual for momentum. Sector ETFs avoid most of the
survivorship bias that comes from picking today's successful companies.
"""

from tearsheet.engine.strategy import BarData, Portfolio, Strategy


class SectorMomentum(Strategy):
    universe = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]
    schedule = "monthly"
    warmup = 252

    def on_bar(self, data: BarData, portfolio: Portfolio) -> None:
        close = data.history("close", 253)
        momentum = (close.iloc[-22] / close.iloc[0] - 1).dropna()
        best = momentum.nlargest(3).index
        portfolio.set_weights({ticker: 1 / 3 for ticker in best})
