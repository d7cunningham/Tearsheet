"""Run a strategy on cached data and build its report.

The command line and the web app both go through here, so they apply the same rules. Above
all, nothing sees the holdout period unless it is asked for, and that is always logged.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from tearsheet.analytics.report import Benchmark, build_report
from tearsheet.analytics.validation import excess_returns, sharpe_stats
from tearsheet.data.cache import Cache
from tearsheet.data.errors import DataError, NotCachedError
from tearsheet.data.factors import risk_free_rate
from tearsheet.data.loader import MEMBER, expand_universe, load_market
from tearsheet.data.tickers import normalise_ticker
from tearsheet.engine.backtest import run_weights
from tearsheet.engine.config import BacktestConfig
from tearsheet.engine.market import Market
from tearsheet.engine.result import BacktestResult
from tearsheet.engine.runner import Limits, StrategyInfo, describe_strategy, run_strategy
from tearsheet.engine.serialize import config_from
from tearsheet.reports import ReportStore
from tearsheet.research_log import ResearchLog, result_version, version_key

_LISTED_GAPS = 10


@dataclass(frozen=True)
class Request:
    """What to backtest. With `holdout`, only the locked final period is traded."""

    source: str
    config: BacktestConfig = field(default_factory=BacktestConfig)
    start: date | None = None
    end: date | None = None
    benchmark: str = "SPY"
    holdout: bool = False


@dataclass(frozen=True)
class Prepared:
    """A strategy with the data it is allowed to see."""

    info: StrategyInfo
    market: Market
    notes: list[str]


@dataclass(frozen=True)
class Workspace:
    """Where everything is stored, and when the holdout begins."""

    storage: Path
    holdout_start: date

    @property
    def cache(self) -> Cache:
        """Downloaded data."""
        return Cache(self.storage)

    @property
    def reports(self) -> ReportStore:
        """Saved backtest reports."""
        return ReportStore(self.storage)

    @property
    def log(self) -> ResearchLog:
        """What has been tried."""
        return ResearchLog(self.storage)


def run_backtest(
    space: Workspace, request: Request, limits: Limits | None = None
) -> tuple[dict[str, Any], BacktestResult]:
    """Backtest a strategy and return its report and raw result."""
    ready = prepare(space, request, limits)
    name = ready.info.name
    notes = ready.notes
    if request.holdout:
        # Logged before the result exists, so a disappointing one can't go unrecorded.
        uses = space.log.record_holdout(name, request.source)
        notes = [_holdout_note(uses, name), *notes]
    result = run_strategy(request.source, ready.market, request.config, limits)
    benchmark, missing = load_benchmark(space.cache, request.benchmark, result.equity_curve)
    factors = space.cache.read_factors()
    report = build_report(
        name,
        request.source,
        result,
        ready.market,
        benchmark,
        factors,
        [*notes, *missing],
        _equal_weight(ready.market, request.config),
    )
    report["version"] = result_version(request.source, report["settings"])
    if not request.holdout:
        rate = risk_free_rate(factors, pd.DatetimeIndex(result.dates)).to_numpy()
        stats = sharpe_stats(excess_returns(result.equity, rate))
        key = version_key(request.source, ready.info.variants[0], request.config)
        space.log.record_trials(name, {key: stats.sharpe if stats else None})
    return report, result


def read_request(report: dict[str, Any], *, holdout: bool) -> Request:
    """Return the request that a saved report came from, for another run on other dates."""
    benchmark = report["benchmark"]["ticker"] if report["benchmark"] else Request.benchmark
    return Request(
        source=report["source"],
        config=config_from(report["settings"]),
        benchmark=benchmark,
        holdout=holdout,
    )


def prepare(space: Workspace, request: Request, limits: Limits | None = None) -> Prepared:
    """Read what a strategy needs and load it, cut off before the holdout."""
    lock = space.holdout_start
    start, end = request.start, request.end
    if start and end and start > end:
        raise DataError("The start date is after the end date")
    if request.holdout:
        if start or end:
            raise DataError("A holdout run always covers the whole holdout. Leave out the dates")
        start = lock
    else:
        if start and start >= lock:
            raise DataError(
                f"Data from {lock} on is kept for the out-of-sample test. Choose an earlier start "
                f"date"
            )
        if end is None or end >= lock:
            end = lock - timedelta(days=1)

    info = describe_strategy(request.source, limits)
    tickers, items, start, notes = expand_universe(
        space.cache, info.universe, info.fundamentals, start, end
    )
    # The comparison is downloaded along with the strategy's own data, so that it isn't dropped.
    benchmark = normalise_ticker(request.benchmark)
    unseen = [] if space.cache.has_prices(benchmark) else [benchmark]
    try:
        market = load_market(space.cache, tickers, start, end, info.warmup, items)
    except NotCachedError as error:
        raise NotCachedError(str(error), [*error.tickers, *unseen]) from error
    if unseen:
        raise NotCachedError(
            f"The comparison, {benchmark}, isn't downloaded yet. "
            f"Run: make data TICKERS={benchmark}",
            unseen,
        )
    if request.holdout and market.dates[market.first_bar] > np.datetime64(lock + timedelta(days=7)):
        notes.append("Trading started late because some history was missing.")
    notes += [*_out_of_date(space.cache, market, end), *_missing_fundamentals(market)]
    return Prepared(info, market, notes)


def load_benchmark(cache: Cache, name: str, curve: pd.Series) -> tuple[Benchmark | None, list[str]]:
    """Return the value of holding one ticker with dividends reinvested.

    A benchmark that doesn't cover the whole backtest would make the comparison wrong, so it is
    left out with an explanation.
    """
    ticker = normalise_ticker(name)
    if not cache.has_prices(ticker):
        return None, [f"No {ticker} comparison, as its prices aren't downloaded."]
    market = load_market(cache, [ticker])
    dates = pd.DatetimeIndex(market.dates)
    if dates[0] > curve.index[0]:
        return None, [
            f"No {ticker} comparison, as its prices only start on {dates[0].date()}. Start the "
            f"backtest on or after that day to compare with it."
        ]
    if dates[-1] < curve.index[-1]:
        return None, [
            f"No {ticker} comparison, as its prices end on {dates[-1].date()}. Refresh them on "
            f"the Data page, or run: make data TICKERS={ticker}"
        ]
    values = (market.last_close * market.return_factor)[:, 0]
    return Benchmark(ticker, pd.Series(values, index=dates)), []


def _equal_weight(market: Market, config: BacktestConfig) -> pd.Series | None:
    """Return an account that held every ticker in equal parts, rebalanced monthly.

    People pick tickers they know did well. Comparing with the same tickers shows how much of a
    result comes from that choice and how much from the strategy's decisions. A strategy that
    reads S&P 500 membership is compared with the members of the day instead.
    """
    if len(market.tickers) < 2:
        return None
    priced = np.isfinite(market.close)
    if MEMBER in market.extra:
        priced &= market.extra[MEMBER] > 0
    weights = priced / np.maximum(1, priced.sum(axis=1, keepdims=True))
    weights *= min(1.0, config.max_leverage)
    return run_weights(weights, market, config, "monthly").equity_curve


def _holdout_note(uses: int, name: str) -> str:
    if uses == 1:
        return f"This is the first out-of-sample test of {name}."
    return (
        f"This is out-of-sample test number {uses} of {name}. If it was changed after an earlier "
        f"one, this period is no longer unseen and the result counts for less."
    )


def _out_of_date(cache: Cache, market: Market, end: date | None) -> list[str]:
    """Explain why a backtest stops early when some tickers have newer prices than others."""
    last = pd.Timestamp(market.dates[-1])
    cached = cache.price_summary().set_index("ticker")["last"].reindex(list(market.tickers))
    if not (cached > last).any():
        return []
    days = cache.read_prices([str(cached.idxmax())])["date"]
    if not ((days > last) & (days <= (pd.Timestamp(end) if end else days.max()))).any():
        return []
    behind = cached[cached == last].index.tolist()
    return [f"Stopped on {last.date()}, the last day with prices for {', '.join(behind)}."]


def _missing_fundamentals(market: Market) -> list[str]:
    """Point out tickers a strategy could barely consider because they had no financials at all.

    A single item that a company never reports, such as a bank's capital spending, is normal and
    isn't mentioned. With S&P 500 membership loaded, only the days a ticker was in the index count.
    """
    items = [values for item, values in market.extra.items() if item != MEMBER]
    if not items:
        return []
    priced = np.isfinite(market.close[market.first_bar :])
    if MEMBER in market.extra:
        priced &= market.extra[MEMBER][market.first_bar :] > 0
    none = np.all([np.isnan(values[market.first_bar :]) for values in items], axis=0)
    share = (priced & none).sum(axis=0) / np.maximum(1, priced.sum(axis=0))
    order = [i for i in np.argsort(-share, kind="stable") if share[i] > 0.1]
    if not order:
        return []
    gaps = [f"{market.tickers[i]} ({share[i]:.0%})" for i in order[:_LISTED_GAPS]]
    if len(order) > _LISTED_GAPS:
        gaps.append(f"{len(order) - _LISTED_GAPS} others")
    return [
        f"No financials on many trading days for {', '.join(gaps)}. The strategy saw them as "
        f"unknown on those days."
    ]
