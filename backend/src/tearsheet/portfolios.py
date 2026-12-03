"""Paper portfolios, traded by hand.

A portfolio is a list of trades. Its history is worked out from them with the backtest engine, so
splits, dividends and costs are treated the same way everywhere. A trade fills at the first
market open after it was entered. One entered with a past date fills at that day's open and is
marked as backdated, because it was made with hindsight.
"""

import json
import os
import secrets
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from tearsheet.analytics.report import build_report, to_json
from tearsheet.backtests import load_benchmark
from tearsheet.data.cache import Cache
from tearsheet.data.errors import DataError, NotCachedError
from tearsheet.data.loader import load_market
from tearsheet.data.prices import NEW_YORK
from tearsheet.data.tickers import normalise_ticker
from tearsheet.engine.config import BacktestConfig
from tearsheet.engine.market import Market
from tearsheet.engine.orders import Order, Placed, run_orders
from tearsheet.engine.result import BacktestResult
from tearsheet.forward import first_open_after
from tearsheet.reports import is_id, new_id


class PortfolioError(DataError):
    """A portfolio or trade isn't possible."""


@dataclass(frozen=True)
class Trade:
    """One order. `day` is set if a date was chosen instead of the next open."""

    id: str
    ticker: str
    shares: float
    entered: str
    day: str | None = None

    @property
    def backdated(self) -> bool:
        """Whether the price was already known when this was entered."""
        return self.day is not None


@dataclass(frozen=True)
class PaperPortfolio:
    """What is stored."""

    id: str
    name: str
    created: str
    cash: float
    benchmark: str
    trades: list[Trade] = field(default_factory=list)

    @property
    def tickers(self) -> list[str]:
        """Every ticker whose prices it needs."""
        return list(dict.fromkeys([self.benchmark, *(trade.ticker for trade in self.trades)]))


@dataclass(frozen=True)
class _Account:
    market: Market
    placed: list[Placed]
    result: BacktestResult


class Portfolios:
    """Reads and writes the portfolios under the storage directory."""

    def __init__(self, storage: Path) -> None:
        self._root = storage / "portfolios"
        self._cache = Cache(storage)

    def all(self) -> list[PaperPortfolio]:
        """Return every portfolio, newest first."""
        paths = sorted(self._root.glob("*.json"), reverse=True) if self._root.exists() else []
        return [self.read(path.stem) for path in paths if is_id(path.stem)]

    def read(self, portfolio_id: str) -> PaperPortfolio:
        """Load one portfolio."""
        path = self._path(portfolio_id)
        if not path.is_file():
            raise PortfolioError("There is no portfolio with this ID")
        stored = json.loads(path.read_text(encoding="utf-8"))
        trades = [Trade(**trade) for trade in stored.pop("trades")]
        return PaperPortfolio(id=portfolio_id, trades=trades, **stored)

    def create(self, name: str, cash: float, benchmark: str, now: datetime) -> PaperPortfolio:
        """Open an empty portfolio."""
        name = " ".join(name.split())
        if not 0 < len(name) <= 60:
            raise PortfolioError("Give the portfolio a name of up to 60 characters")
        BacktestConfig(initial_cash=cash)  # Checks the amount.
        ticker = normalise_ticker(benchmark)
        if not self._cache.has_prices(ticker):
            raise NotCachedError(f"No cached prices for {ticker}", [ticker])
        portfolio = PaperPortfolio(new_id(name), name, now.isoformat(), cash, ticker)
        self._save(portfolio)
        return portfolio

    def delete(self, portfolio_id: str) -> None:
        """Delete a portfolio for good."""
        self.read(portfolio_id)
        self._path(portfolio_id).unlink()

    def trade(
        self, portfolio_id: str, ticker: str, shares: float, day: date | None, now: datetime
    ) -> PaperPortfolio:
        """Add a trade, if the cash and shares for it are there."""
        portfolio = self.read(portfolio_id)
        ticker = normalise_ticker(ticker)
        if not np.isfinite(shares) or shares == 0:
            raise PortfolioError("Enter a number of shares")
        if not self._cache.has_prices(ticker):
            raise NotCachedError(f"No cached prices for {ticker}", [ticker])
        if day is not None:
            self._check_day(ticker, day, now)
        new = Trade(
            secrets.token_hex(4),
            ticker,
            shares,
            now.astimezone(UTC).isoformat(timespec="seconds"),
            day.isoformat() if day else None,
        )
        changed = replace(portfolio, trades=[*portfolio.trades, new])
        self._check(changed, portfolio)
        self._save(changed)
        return changed

    def remove_trade(self, portfolio_id: str, trade_id: str) -> PaperPortfolio:
        """Remove a trade, as if it had never been entered."""
        portfolio = self.read(portfolio_id)
        kept = [trade for trade in portfolio.trades if trade.id != trade_id]
        if len(kept) == len(portfolio.trades):
            raise PortfolioError("There is no trade with this ID")
        changed = replace(portfolio, trades=kept)
        self._check(changed, portfolio)
        self._save(changed)
        return changed

    def summary(self, portfolio: PaperPortfolio) -> dict[str, Any]:
        """Return the line shown in the list of portfolios."""
        account = self._account(portfolio)
        equity = float(account.result.equity[-1])
        return {
            "id": portfolio.id,
            "name": portfolio.name,
            "created": portfolio.created,
            "as_of": str(account.market.dates[-1]),
            "equity": equity,
            "total_return": equity / portfolio.cash - 1,
            "positions": int((account.result.positions[-1] != 0).sum()),
        }

    def view(self, portfolio: PaperPortfolio) -> dict[str, Any]:
        """Return everything the page shows, as plain JSON data."""
        account = self._account(portfolio)
        market, result = account.market, account.result
        report = None
        if len(result.dates) > 1:
            benchmark, notes = load_benchmark(self._cache, portfolio.benchmark, result.equity_curve)
            factors = self._cache.read_factors()
            report = build_report(portfolio.name, "", result, market, benchmark, factors, notes)
        profits = (
            {row["ticker"]: row["profit"] for row in report["contributions"]} if report else {}
        )
        last = market.last_close[-1]
        asked, missing = _asked(portfolio, account), _shortfalls(portfolio, account)
        trades = []
        for trade, batch in zip(portfolio.trades, account.placed, strict=True):
            filled = batch.due < len(market.dates)
            column = market.tickers.index(trade.ticker)
            key = (str(market.dates[batch.due]) if filled else None, trade.ticker)
            trades.append(
                asdict(trade)
                | {
                    "backdated": trade.backdated,
                    "filled": key[0],
                    # Below 1 if the price rose so much overnight that the cash ran out.
                    "part": 1 - missing[key] / abs(asked[key]) if key in missing else 1.0,
                    "price": float(market.open[batch.due, column]) if filled else None,
                }
            )
        view = self.summary(portfolio) | {
            "initial_cash": portfolio.cash,
            "benchmark": portfolio.benchmark,
            "cash": float(result.cash[-1]),
            "holdings": [
                {
                    "ticker": market.tickers[i],
                    "shares": float(result.positions[-1, i]),
                    "price": float(last[i]),
                    "value": float(result.positions[-1, i] * last[i]),
                    "weight": float(result.weights[-1, i]),
                    "profit": profits.get(market.tickers[i]),
                }
                for i in np.argsort(-result.weights[-1])
                if result.positions[-1, i]
            ],
            "trades": trades[::-1],
            "report": report,
        }
        clean: dict[str, Any] = to_json(view)
        return clean

    # Internals

    def _account(self, portfolio: PaperPortfolio) -> _Account:
        days = self._cache.read_prices([portfolio.benchmark])["date"]
        created = datetime.fromisoformat(portfolio.created).astimezone(NEW_YORK).date()
        first = min([created, *(date.fromisoformat(t.day) for t in portfolio.trades if t.day)])
        # The bar before the first possible trade, so that the history starts with only cash.
        before = days[days < pd.Timestamp(first)]
        start = (before.iloc[-1] if len(before) else days.iloc[0]).date()
        market = load_market(self._cache, portfolio.tickers, start)
        placed = [_place(trade, market) for trade in portfolio.trades]
        config = BacktestConfig(initial_cash=portfolio.cash)
        return _Account(market, placed, run_orders(placed, market, config))

    def _check_day(self, ticker: str, day: date, now: datetime) -> None:
        dates = self._cache.read_prices([ticker])["date"]
        if day > now.astimezone(NEW_YORK).date():
            raise PortfolioError("That date is in the future. Leave it empty for the next open")
        if pd.Timestamp(day) < dates.iloc[0]:
            raise PortfolioError(f"{ticker} only has prices from {dates.iloc[0].date()}")

    def _check(self, portfolio: PaperPortfolio, before: PaperPortfolio) -> None:
        """Refuse a change that needs more cash or shares than there are.

        A price can jump overnight, so that an accepted order can't be filled in full. That has
        happened and must not stand in the way of later trades, so only new shortfalls count.
        """
        account = self._account(portfolio)
        market, result = account.market, account.result
        held = result.positions
        if (held < -1e-9).any():
            bar, i = np.argwhere(held < -1e-9)[0]
            raise PortfolioError(
                f"That would sell more {market.tickers[i]} than you hold on {result.dates[bar]}"
            )
        asked = _asked(portfolio, account)
        waiting = {t: shares for (day, t), shares in asked.items() if day is None}
        known = _shortfalls(before, self._account(before))
        for (day, ticker), missing in _shortfalls(portfolio, account).items():
            if missing > known.get((day, ticker), 0.0) + 1e-6 * abs(asked[day, ticker]):
                raise PortfolioError(
                    f"There isn't enough cash for {asked[day, ticker]:g} {ticker} on {day}"
                )
        cash = float(result.cash[-1])
        for ticker, shares in waiting.items():
            i = market.tickers.index(ticker)
            if held[-1, i] + shares < -1e-9:
                raise PortfolioError(f"You hold {held[-1, i]:g} {ticker}, so you can't sell more")
            cash -= shares * float(market.last_close[-1, i])
        if waiting and cash < 0:
            raise PortfolioError(
                f"At the latest prices, that costs ${-cash:,.0f} more than you have in cash"
            )

    def _path(self, portfolio_id: str) -> Path:
        if not is_id(portfolio_id):
            raise PortfolioError("There is no portfolio with this ID")
        return self._root / f"{portfolio_id}.json"

    def _save(self, portfolio: PaperPortfolio) -> None:
        self._root.mkdir(parents=True, exist_ok=True)
        stored = asdict(portfolio)
        del stored["id"]
        path = self._path(portfolio.id)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(stored, allow_nan=False, indent=1), encoding="utf-8")
        os.replace(temporary, path)


def _place(trade: Trade, market: Market) -> Placed:
    orders = {trade.ticker: Order("shares", trade.shares)}
    if trade.day is not None:
        due = int(np.searchsorted(market.dates, np.datetime64(trade.day)))
        due = _next_priced(market, trade.ticker, due)
        return Placed(due, due, orders)  # Already in that day's shares.
    opens = first_open_after(market.dates, datetime.fromisoformat(trade.entered))
    return Placed(opens - 1, _next_priced(market, trade.ticker, opens), orders)


def _next_priced(market: Market, ticker: str, bar: int) -> int:
    """Return the first bar from `bar` on at which the ticker has an opening price."""
    prices = market.open[bar:, market.tickers.index(ticker)]
    priced = np.flatnonzero(np.isfinite(prices))
    return bar + int(priced[0]) if priced.size else len(market.dates)


def _asked(portfolio: PaperPortfolio, account: _Account) -> dict[tuple[str | None, str], float]:
    """Add up the shares ordered per day and ticker. Orders still waiting have no day."""
    dates = account.market.dates
    asked: dict[tuple[str | None, str], float] = {}
    for trade, batch in zip(portfolio.trades, account.placed, strict=True):
        key = (str(dates[batch.due]) if batch.due < len(dates) else None, trade.ticker)
        asked[key] = asked.get(key, 0.0) + _split_adjusted(batch, trade, account.market)
    return asked


def _shortfalls(
    portfolio: PaperPortfolio, account: _Account
) -> dict[tuple[str | None, str], float]:
    """Return the shares that were ordered but not traded, where there are any."""
    done = account.result.trades.groupby(["date", "ticker"])["shares"].sum()
    short: dict[tuple[str | None, str], float] = {}
    for (day, ticker), shares in _asked(portfolio, account).items():
        if day is None or abs(shares) < 1e-9:
            continue
        missing = abs(shares - float(done.get((pd.Timestamp(day), ticker), 0.0)))
        if missing > 1e-6 * abs(shares):
            short[day, ticker] = missing
    return short


def _split_adjusted(batch: Placed, trade: Trade, market: Market) -> float:
    column = market.tickers.index(trade.ticker)
    return trade.shares * float(market.split[batch.bar + 1 : batch.due + 1, column].prod())
