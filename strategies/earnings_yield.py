"""Each month, hold the five cheapest of fifteen large companies by earnings yield.

This demonstrates point-in-time fundamentals: each decision uses only reports already filed.
Don't read its return as evidence. The list was picked from companies known to have done
well, which is survivorship bias.
"""

from tearsheet.engine.strategy import BarData, Portfolio, Strategy


class EarningsYield(Strategy):
    universe = [
        "AAPL", "MSFT", "JNJ", "PG", "KO", "PEP", "WMT", "HD", "MCD", "CSCO",
        "INTC", "PFE", "MRK", "CVX", "XOM",
    ]  # fmt: skip
    fundamentals = ["net_income", "market_cap"]
    schedule = "monthly"

    holdings = 5
    grid = {"holdings": [3, 5, 8]}

    def on_bar(self, data: BarData, portfolio: Portfolio) -> None:
        earnings_yield = data.current("net_income") / data.current("market_cap")
        cheapest = earnings_yield.dropna().nlargest(self.holdings).index
        portfolio.set_weights({ticker: 1 / self.holdings for ticker in cheapest})
