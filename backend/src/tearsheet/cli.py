"""The `tearsheet` command."""

import argparse
import sys
import time
from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from tearsheet.analytics.report import summary
from tearsheet.backtests import Request, Workspace, run_backtest
from tearsheet.config import get_settings
from tearsheet.data.cache import Cache
from tearsheet.data.concepts import CONCEPTS
from tearsheet.data.edgar import EdgarClient
from tearsheet.data.errors import DataError
from tearsheet.data.loader import load_fundamentals, load_splits
from tearsheet.data.prices import NEW_YORK
from tearsheet.data.tickers import normalise_ticker
from tearsheet.data.update import Update, update_factors, update_fundamentals, update_prices
from tearsheet.data.wikimedia import WikimediaClient
from tearsheet.data.yahoo import YahooPrices
from tearsheet.engine.config import BacktestConfig, Costs
from tearsheet.engine.errors import EngineError
from tearsheet.scoreboard import Scoreboard, ScoreSources
from tearsheet.validate import WalkForward, add_checks, run_validation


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
    _add_run_options(backtest)
    backtest.add_argument("--no-save", action="store_true", help="don't save a report")
    backtest.add_argument(
        "--holdout",
        action="store_true",
        help="test on the final period, out of sample. This is logged",
    )
    backtest.set_defaults(handler=_backtest)

    validate = commands.add_parser("validate", help="check whether a result is likely to be real")
    _add_run_options(validate)
    walk = WalkForward()
    validate.add_argument("--train-months", type=int, default=walk.train_months)
    validate.add_argument("--test-months", type=int, default=walk.test_months)
    validate.set_defaults(handler=_validate)

    scores = commands.add_parser("score", help="score the S&P 500 and test the score on the past")
    steps = scores.add_subparsers(required=True, metavar="ACTION")
    refresh = steps.add_parser("update", help="download what is needed and score every company")
    refresh.set_defaults(handler=_score_update)
    test = steps.add_parser("test", help="test the score on the past")
    test.add_argument(
        "--holdout", action="store_true", help="test on the locked final period. This is logged"
    )
    test.set_defaults(handler=_score_test)
    return parser


def _add_run_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("file", type=Path)
    parser.add_argument("--start", type=date.fromisoformat, metavar="YYYY-MM-DD")
    parser.add_argument("--end", type=date.fromisoformat, metavar="YYYY-MM-DD")
    defaults, costs = BacktestConfig(), Costs()
    parser.add_argument("--cash", type=float, default=defaults.initial_cash)
    parser.add_argument("--fill-at", choices=["open", "close"], default=defaults.fill_at)
    parser.add_argument("--max-leverage", type=float, default=defaults.max_leverage)
    parser.add_argument("--spread-bps", type=float, default=costs.spread_bps)
    parser.add_argument("--slippage-bps", type=float, default=costs.slippage_bps)
    parser.add_argument("--benchmark", default="SPY", metavar="TICKER")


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
    prices = cache.price_summary()
    if prices.empty:
        print("Nothing cached yet. Run: tearsheet data update SPY")
        return 0
    companies = cache.read_companies()
    prices["first"] = prices["first"].dt.date
    prices["last"] = prices["last"].dt.date
    prices["financials"] = [
        "yes" if t in companies and cache.has_facts(companies[t]) else "no"
        for t in prices["ticker"]
    ]
    print(prices.to_string(index=False))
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


def _space() -> Workspace:
    settings = get_settings()
    return Workspace(settings.storage_dir, settings.holdout_start)


def _request(args: argparse.Namespace) -> Request:
    return Request(
        source=args.file.read_text(encoding="utf-8"),
        config=BacktestConfig(
            initial_cash=args.cash,
            fill_at=args.fill_at,
            max_leverage=args.max_leverage,
            costs=Costs(spread_bps=args.spread_bps, slippage_bps=args.slippage_bps),
        ),
        start=args.start,
        end=args.end,
        benchmark=args.benchmark,
        holdout=getattr(args, "holdout", False),
    )


def _backtest(args: argparse.Namespace, _: Cache) -> int:
    space = _space()
    began = time.perf_counter()
    report, result = run_backtest(space, _request(args))
    elapsed = time.perf_counter() - began
    _print_report(report)
    print(f"Run time     {elapsed:.2f}s, including loading data and building the report")
    if not args.holdout:
        print(f"\nData from {space.holdout_start} on is kept for the out-of-sample test.")
    if result.logs:
        print(f"\nStrategy output:\n{result.logs}")
    # An out-of-sample test belongs to a saved backtest, so on its own it is only shown.
    if not args.no_save and not args.holdout:
        add_checks(space, _request(args), report)
        report_id = space.reports.save(report, summary(report), result.trades)
        print(f"\nFull report: http://localhost:8080/backtests/{report_id}")
        print("(Start the app first with: docker compose up)")
    return 0


def _score_update(_: argparse.Namespace, __: Cache) -> int:
    sources = ScoreSources(
        YahooPrices(), EdgarClient(get_settings().sec_user_agent), WikimediaClient(), _show_step
    )
    result = Scoreboard(_space()).update(sources, datetime.now(UTC))
    print(f"\nScored {result['scored']} companies.")
    return 0


def _score_test(args: argparse.Namespace, _: Cache) -> int:
    result = Scoreboard(_space()).study(datetime.now(UTC), args.holdout, _show_step)
    print(f"\nTested from {result['start']} to {result['end']}.")
    print(f"\n{'Fifth':<12}{'per year':>10}{'Sharpe':>8}")
    for group in result["groups"]:
        ratio = _ratio(group["sharpe"])
        print(f"{group['name']:<12}{group['annual_return']:>10.1%}{ratio:>8}")
    if result["spread"]:
        mean, t_stat = result["spread"]["mean"], result["spread"]["t_stat"]
        print(f"\nTop minus bottom: {mean:.1%} a year (t-stat {t_stat:.1f})")
    return 0


def _show_step(message: str) -> None:
    print(f"\r{message:<70}", end="", flush=True)


def _validate(args: argparse.Namespace, _: Cache) -> int:
    space = _space()
    walk = WalkForward(args.train_months, args.test_months)
    report = run_validation(space, _request(args), walk)
    _print_validation(report)
    return 0


def _print_validation(report: dict[str, Any]) -> None:
    print(f"{report['name']}, {report['start']} to {report['end']}\n")
    walk, spread, sure = report["walk_forward"], report["bootstrap"], report["probabilistic"]
    print(f"Sharpe ratio        {_ratio(report['metrics']['sharpe'])} with its default parameters")
    if walk:
        print(
            f"Walk-forward        {_ratio(walk['metrics']['sharpe'])} when parameters are chosen "
            f"on past data only"
        )
    elif len(report["variants"]) < 2:
        print("Walk-forward        skipped, as the strategy has no grid of parameters to choose")
    else:
        print("Walk-forward        skipped, as there isn't enough history")
    low, high = spread["annual_return"][0], spread["annual_return"][-1]
    print(f"Likely range        {low:.1%} to {high:.1%} a year, in 90% of reshuffled histories")
    chance, benchmark = spread["chance_of_beating_benchmark"], report["benchmark"]
    if benchmark:
        print(f"{'':<20}and ended ahead of {benchmark['ticker']} in {chance:.0%} of them")
    if sure:
        print(
            f"Probabilistic       {sure['probability']:.0%} confidence that the true ratio beats 0"
        )
        if sure["benchmark_probability"] is not None:
            print(
                f"{'':<20}and {sure['benchmark_probability']:.0%} that it is above "
                f"{benchmark['ticker']}'s {_ratio(sure['benchmark_sharpe'])}"
            )
        print(f"{'':<20}This doesn't allow for the {sure['versions']} version(s) tried")
    for warning in report["warnings"]:
        print(f"\nWarning: {warning}")


def _ratio(value: float | None) -> str:
    return "-" if value is None else f"{value:.2f}"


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
    print(f"Interest     ${activity['interest']:,.0f}")
    if report["attribution"]:
        alpha = report["attribution"]["alpha"]
        print(f"Alpha        {alpha['value']:.1%} a year (t-stat {alpha['t_stat']:.1f})")
    if report["open_orders"]:
        print("\nOrders for the next bar, after the data ends:")
        for name, order in report["open_orders"].items():
            print(f"  {name}: {order}")
    for warning in report["warnings"]:
        print(f"\nWarning: {warning}")


if __name__ == "__main__":
    sys.exit(main())
