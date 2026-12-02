"""The `tearsheet` command."""

import argparse
import sys
import time
from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from tearsheet.analytics.summary import Summary, summarise
from tearsheet.config import get_settings
from tearsheet.data.cache import Cache
from tearsheet.data.concepts import CONCEPTS
from tearsheet.data.edgar import EdgarClient
from tearsheet.data.errors import DataError
from tearsheet.data.loader import load_fundamentals, load_market, load_splits
from tearsheet.data.prices import NEW_YORK
from tearsheet.data.tickers import normalise_ticker
from tearsheet.data.update import Update, update_fundamentals, update_prices
from tearsheet.data.yahoo import YahooPrices
from tearsheet.engine.config import BacktestConfig, Costs
from tearsheet.engine.errors import EngineError
from tearsheet.engine.market import Market
from tearsheet.engine.runner import describe_strategy, run_strategy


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
    update = actions.add_parser("update", help="download prices and SEC financials")
    update.add_argument("tickers", nargs="+", metavar="TICKER")
    update.add_argument("--prices-only", action="store_true", help="skip SEC financials")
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
    backtest.set_defaults(handler=_backtest)
    return parser


def _update(args: argparse.Namespace, cache: Cache) -> int:
    results = update_prices(cache, YahooPrices(), args.tickers)
    _print_updates(results)
    if not args.prices_only:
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

    curve = result.equity_curve
    days = pd.DatetimeIndex(curve.index)
    print(f"{info.name}, {days[0].date()} to {days[-1].date()}\n")
    rows = [("Strategy", summarise(curve))]
    if cache.has_prices(normalise_ticker(args.benchmark)):
        rows.append((args.benchmark.upper(), _benchmark(cache, args.benchmark, curve)))
    print(f"{'':<12}{'total':>10}{'per year':>10}{'worst drop':>12}")
    for name, s in rows:
        print(f"{name:<12}{s.total_return:>10.1%}{s.annual_return:>10.1%}{s.max_drawdown:>12.1%}")
    print(f"\nFinal value  ${curve.iloc[-1]:,.2f} from ${config.initial_cash:,.2f}")
    print(f"Trades       {len(result.trades):,}")
    print(f"Costs        ${result.trades['cost'].sum() + result.financing:,.2f}")
    print(f"Run time     {elapsed:.2f}s, including process startup")
    if result.open_orders:
        print("\nOrders for the next bar, after the data ends:")
        for ticker, order in result.open_orders.items():
            print(f"  {ticker}: {order}")
    for warning in (*_missing_fundamentals(market), *result.warnings):
        print(f"\nWarning: {warning}")
    if result.logs:
        print(f"\nStrategy output:\n{result.logs}")
    return 0


def _missing_fundamentals(market: Market) -> list[str]:
    """Point out tickers a strategy could barely consider because their financials are absent."""
    priced = np.isfinite(market.close[market.first_bar :])
    messages = []
    for item, values in market.extra.items():
        missing = priced & np.isnan(values[market.first_bar :])
        for i, ticker in enumerate(market.tickers):
            share = missing[:, i].sum() / max(1, priced[:, i].sum())
            if share > 0.1:
                messages.append(f"{ticker} has no {item} on {share:.0%} of its trading days.")
    return messages


def _benchmark(cache: Cache, ticker: str, curve: pd.Series) -> Summary:
    """Summarise holding one ticker with dividends reinvested, over the same days."""
    market = load_market(cache, [ticker])
    index = pd.Series(
        (market.last_close * market.return_factor)[:, 0], index=pd.DatetimeIndex(market.dates)
    )
    return summarise(index.reindex(curve.index, method="ffill").dropna())


if __name__ == "__main__":
    sys.exit(main())
