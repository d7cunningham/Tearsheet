"""The `tearsheet` command."""

import argparse
import sys
import time
from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from tearsheet.analytics.report import Benchmark, build_report
from tearsheet.config import get_settings
from tearsheet.data.cache import Cache
from tearsheet.data.concepts import CONCEPTS
from tearsheet.data.edgar import EdgarClient
from tearsheet.data.errors import DataError
from tearsheet.data.loader import load_fundamentals, load_market, load_splits
from tearsheet.data.prices import NEW_YORK
from tearsheet.data.tickers import normalise_ticker
from tearsheet.data.update import Update, update_factors, update_fundamentals, update_prices
from tearsheet.data.yahoo import YahooPrices
from tearsheet.engine.config import BacktestConfig, Costs
from tearsheet.engine.errors import EngineError
from tearsheet.engine.market import Market
from tearsheet.engine.runner import describe_strategy, run_strategy
from tearsheet.reports import ReportStore


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line interface and return an exit code."""
    args = _parser().parse_args(argv)
    cache = Cache(get_settings().storage_dir)
    try:
        code: int = args.handler(args, cache)
    except (DataError, EngineError, OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return code


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tearsheet", description=__doc__)
    commands = parser.add_subparsers(required=True, metavar="COMMAND")

    data = commands.add_parser("data", help="download and inspect cached data")
    actions = data.add_subparsers(required=True, metavar="ACTION")
    update = actions.add_parser("update", help="download prices, SEC financials and factors")
    update.add_argument("tickers", nargs="+", metavar="TICKER")
    update.add_argument(
        "--prices-only", action="store_true", help="skip SEC financials and factors"
    )
    update.set_defaults(handler=_update)
    status = actions.add_parser("status", help="list cached prices")
    status.set_defaults(handler=_status)

    financials = commands.add_parser(
        "financials", help="show a company's financials as they were known on a date"
    )
    financials.add_argument("ticker")
    financials.add_argument("--as-of", type=date.fromisoformat, default=None, metavar="YYYY-MM-DD")
    financials.set_defaults(handler=_financials)

    backtest = commands.add_parser("backtest", help="run a strategy file on cached data")
    backtest.add_argument("file", type=Path)
    backtest.add_argument("--start", type=date.fromisoformat, metavar="YYYY-MM-DD")
    backtest.add_argument("--end", type=date.fromisoformat, metavar="YYYY-MM-DD")
    defaults, costs = BacktestConfig(), Costs()
    backtest.add_argument("--cash", type=float, default=defaults.initial_cash)
    backtest.add_argument("--fill-at", choices=["open", "close"], default=defaults.fill_at)
    backtest.add_argument("--max-leverage", type=float, default=defaults.max_leverage)
    backtest.add_argument("--spread-bps", type=float, default=costs.spread_bps)
    backtest.add_argument("--slippage-bps", type=float, default=costs.slippage_bps)
    backtest.add_argument("--benchmark", default="SPY", metavar="TICKER")
    backtest.add_argument("--no-save", action="store_true", help="don't save a report")
    backtest.set_defaults(handler=_backtest)
    return parser


def _update(args: argparse.Namespace, cache: Cache) -> int:
    results = update_prices(cache, YahooPrices(), args.tickers)
    _print_updates(results)
    if not args.prices_only:
        results.append(update_factors(cache))
        _print_updates(results[-1:])
        agent = get_settings().sec_user_agent
        if agent:
            financials = update_fundamentals(cache, EdgarClient(agent), args.tickers)
            _print_updates(financials)
            results += financials
        else:
            print("Skipped SEC financials: TEARSHEET_SEC_USER_AGENT is not set in .env.")
    return 0 if all(result.ok for result in results) else 1


def _print_updates(results: list[Update]) -> None:
    for result in results:
        mark = "ok    " if result.ok else "FAILED"
        print(f"{mark} {result.ticker:<8} {result.kind:<11} {result.message}")


def _status(_: argparse.Namespace, cache: Cache) -> int:
    summary = cache.price_summary()
    if summary.empty:
        print("Nothing cached yet. Run: tearsheet data update SPY")
        return 0
    companies = cache.read_companies()
    summary["first"] = summary["first"].dt.date
    summary["last"] = summary["last"].dt.date
    summary["financials"] = [
        "yes" if t in companies and cache.has_facts(companies[t]) else "no"
        for t in summary["ticker"]
    ]
    print(summary.to_string(index=False))
    return 0


def _financials(args: argparse.Namespace, cache: Cache) -> int:
    ticker = normalise_ticker(args.ticker)
    as_of = args.as_of or datetime.now(NEW_YORK).date()
    company = load_fundamentals(cache, ticker)
    print(f"{ticker} as known before {as_of}. Flows cover the trailing twelve months.\n")
    print(f"{'':<30}{'value':>20}   {'period end':<12}{'filed':<12}")
    for item in CONCEPTS:
        value = company.latest(item, as_of)
        if value:
            print(f"{item:<30}{value.value:>20,.0f}   {value.period_end!s:<12}{value.filed!s:<12}")
    if cache.has_prices(ticker):
        shares = company.shares_outstanding(as_of, load_splits(cache, ticker))
        prices = cache.read_prices([ticker])
        prices = prices[prices["date"] <= pd.Timestamp(as_of)]
        if shares and not prices.empty:
            close = float(prices["close"].iloc[-1])
            print(f"\n{'shares_outstanding':<30}{shares.value:>20,.0f}")
            print(f"{'price':<30}{close:>20,.2f}")
            print(f"{'market_cap':<30}{shares.value * close:>20,.0f}")
    return 0


def _backtest(args: argparse.Namespace, cache: Cache) -> int:
    source = args.file.read_text(encoding="utf-8")
    config = BacktestConfig(
        initial_cash=args.cash,
        fill_at=args.fill_at,
        max_leverage=args.max_leverage,
        costs=Costs(spread_bps=args.spread_bps, slippage_bps=args.slippage_bps),
    )
    info = describe_strategy(source)
    market = load_market(cache, info.universe, args.start, args.end, info.warmup, info.fundamentals)
    began = time.perf_counter()
    result = run_strategy(source, market, config)
    elapsed = time.perf_counter() - began

    benchmark, notes = _benchmark(cache, normalise_ticker(args.benchmark), result.equity_curve)
    report = build_report(
        info.name,
        source,
        result,
        market,
        benchmark,
        cache.read_factors(),
        [*_out_of_date(cache, market, args.end), *notes, *_missing_fundamentals(market)],
    )
    _print_report(report)
    print(f"Run time     {elapsed:.2f}s, including process startup")
    if result.logs:
        print(f"\nStrategy output:\n{result.logs}")
    if not args.no_save:
        report_id = ReportStore(get_settings().storage_dir).save(report, result.trades)
        print(f"\nFull report: http://localhost:8080/backtests/{report_id}")
        print("(Start the app first with: docker compose up)")
    return 0


def _print_report(report: dict[str, Any]) -> None:
    print(f"{report['name']}, {report['start']} to {report['end']}\n")
    rows = [("Strategy", report["metrics"])]
    if report["benchmark"]:
        rows.append((report["benchmark"]["ticker"], report["benchmark"]["metrics"]))
    print(f"{'':<12}{'total':>10}{'per year':>10}{'worst drop':>12}{'Sharpe':>8}")
    for name, m in rows:
        sharpe = "-" if m["sharpe"] is None else f"{m['sharpe']:.2f}"
        print(
            f"{name:<12}{m['total_return']:>10.1%}{m['annual_return']:>10.1%}"
            f"{m['max_drawdown']['depth']:>12.1%}{sharpe:>8}"
        )
    activity = report["activity"]
    initial = report["settings"]["initial_cash"]
    print(f"\nFinal value  ${report['series']['equity'][-1]:,.0f} from ${initial:,.0f}")
    print(f"Trades       {activity['trades']:,}")
    print(f"Costs        ${activity['costs'] + activity['financing']:,.0f}")
    if report["attribution"]:
        alpha = report["attribution"]["alpha"]
        print(f"Alpha        {alpha['value']:.1%} a year (t-stat {alpha['t_stat']:.1f})")
    if report["open_orders"]:
        print("\nOrders for the next bar, after the data ends:")
        for name, order in report["open_orders"].items():
            print(f"  {name}: {order}")
    for warning in report["warnings"]:
        print(f"\nWarning: {warning}")


def _benchmark(cache: Cache, ticker: str, curve: pd.Series) -> tuple[Benchmark | None, list[str]]:
    """Return the value of holding one ticker with dividends reinvested.

    A benchmark that doesn't cover the whole backtest would make the comparison wrong, so it is
    left out with an explanation.
    """
    if not cache.has_prices(ticker):
        return None, [f"No {ticker} comparison. Run: make data TICKERS={ticker}"]
    market = load_market(cache, [ticker])
    dates = pd.DatetimeIndex(market.dates)
    if dates[0] > curve.index[0]:
        return None, [f"No {ticker} comparison, as its prices only start on {dates[0].date()}."]
    if dates[-1] < curve.index[-1]:
        return None, [
            f"No {ticker} comparison, as its prices end on {dates[-1].date()}. "
            f"Run: make data TICKERS={ticker}"
        ]
    values = (market.last_close * market.return_factor)[:, 0]
    return Benchmark(ticker, pd.Series(values, index=dates)), []


def _out_of_date(cache: Cache, market: Market, end: date | None) -> list[str]:
    """Explain why a backtest stops early when some tickers have newer prices than others."""
    last = pd.Timestamp(market.dates[-1])
    cached = cache.price_summary().set_index("ticker")["last"].reindex(list(market.tickers))
    if end is not None or not (cached > last).any():
        return []
    behind = cached[cached == last].index.tolist()
    return [f"Stopped on {last.date()}, the last day with prices for {', '.join(behind)}."]


def _missing_fundamentals(market: Market) -> list[str]:
    """Point out tickers a strategy could barely consider because their financials are absent."""
    priced = np.isfinite(market.close[market.first_bar :])
    messages = []
    for item, values in market.extra.items():
        missing = priced & np.isnan(values[market.first_bar :])
        share = missing.sum(axis=0) / np.maximum(1, priced.sum(axis=0))
        gaps = [f"{t} ({s:.0%})" for t, s in zip(market.tickers, share, strict=True) if s > 0.1]
        if gaps:
            messages.append(f"{item} is missing on many trading days for {', '.join(gaps)}.")
    return messages


if __name__ == "__main__":
    sys.exit(main())
