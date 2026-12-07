"""Backtest settings: capital, execution timing and trading costs."""

from dataclasses import dataclass, field, fields
from typing import Literal


@dataclass(frozen=True)
class Costs:
    """Trading cost model.

    The defaults suit liquid US large caps and ETFs at a commission-free broker. Raise them
    for smaller stocks.

    Attributes:
        spread_bps: Full bid-ask spread. Each trade pays half.
        slippage_bps: Extra cost per trade on top of the half spread.
        impact: Market impact. Adds `impact * sqrt(order shares / day's volume)` as a fraction
            of price, so 0.1 means an order for 1% of the day's volume pays an extra 1%.
        commission_per_share: In dollars.
        commission_min: Minimum commission per order, in dollars.
        commission_rate: Fraction of trade value.
        borrow_rate: Yearly rate charged on short positions and on borrowed cash.
    """

    spread_bps: float = 2.0
    slippage_bps: float = 1.0
    impact: float = 0.0
    commission_per_share: float = 0.0
    commission_min: float = 0.0
    commission_rate: float = 0.0
    borrow_rate: float = 0.05

    def __post_init__(self) -> None:
        for item in fields(self):
            if not 0 <= getattr(self, item.name) < float("inf"):
                raise ValueError(f"{item.name} must be zero or more")

    @classmethod
    def zero(cls) -> "Costs":
        """Return a model with no costs, for tests and comparisons."""
        return cls(spread_bps=0, slippage_bps=0, borrow_rate=0)


@dataclass(frozen=True)
class BacktestConfig:
    """Settings for one run.

    Attributes:
        initial_cash: Starting capital in dollars.
        fill_at: Whether orders fill at the open or the close of the fill bar.
        delay: Bars between deciding and filling. At least 1, so a signal can never trade on
            the prices that produced it.
        max_leverage: Cap on gross exposure (longs plus shorts) relative to equity when
            trading. 1.0 means no borrowing.
        whole_shares: Round orders down to whole shares.
        cash_interest: Whether idle cash earns the Treasury bill rate, as in a money market fund.
        delisting_recovery: Fraction of the last price received for a long position whose
            price history ends. 1.0 is optimistic for bankruptcies.
        costs: Trading cost model.
    """

    initial_cash: float = 100_000.0
    fill_at: Literal["open", "close"] = "open"
    delay: int = 1
    max_leverage: float = 1.0
    whole_shares: bool = False
    delisting_recovery: float = 1.0
    cash_interest: bool = True
    costs: Costs = field(default_factory=Costs)

    def __post_init__(self) -> None:
        if not 0 < self.initial_cash < float("inf"):
            raise ValueError("initial_cash must be positive")
        if self.fill_at not in ("open", "close"):
            raise ValueError("fill_at must be 'open' or 'close'")
        if not isinstance(self.delay, int) or self.delay < 1:
            raise ValueError("delay must be a whole number of at least 1")
        if not 0 < self.max_leverage < float("inf"):
            raise ValueError("max_leverage must be positive")
        if not 0 <= self.delisting_recovery <= 1:
            raise ValueError("delisting_recovery must be between 0 and 1")
