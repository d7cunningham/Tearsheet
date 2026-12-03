"""The company report: everything the report page shows, as plain JSON data.

It is built from cached data only, so it is the same each time, and from what had been filed and
traded by `as_of`.
"""

from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd

from tearsheet.analytics.report import rounded, to_json
from tearsheet.data.cache import Cache
from tearsheet.data.company import INDUSTRIES, Filing, Profile, load_profile, treasury_yield
from tearsheet.data.errors import DataError, NotCachedError
from tearsheet.data.loader import load_market, load_splits
from tearsheet.data.segments import Breakdown, parse_breakdowns, parse_labels, plain_name
from tearsheet.engine.market import Market
from tearsheet.research import dcf
from tearsheet.research.comps import Company, compare
from tearsheet.research.filings import build_filings
from tearsheet.research.financials import Year, load_financials, ratio
from tearsheet.research.industry import FINANCE, sector_of
from tearsheet.research.opinion import STREET, build_sentiment, build_street
from tearsheet.research.quality import check_quality
from tearsheet.research.rating import rate
from tearsheet.research.target import Inputs, own_multiples, set_target

SCHEMA = 4
MARKET = "SPY"

_CHART_YEARS = 5
_BETA_WEEKS = 260
_LEAST_WEEKS = 52
_LEAST_MULTIPLES = 3
_BREAKDOWN_YEARS = 5

# XBRL names countries by code or by these words.
_PLACES = {
    "US": "United States",
    "CN": "China",
    "TW": "Taiwan",
    "JP": "Japan",
    "GB": "United Kingdom",
    "DE": "Germany",
    "CA": "Canada",
    "NonUsMember": "Outside the US",
    "AmericasMember": "Americas",
    "EMEAMember": "Europe, Middle East and Africa",
}


def build_company_report(
    cache: Cache,
    ticker: str,
    peers: Sequence[str],
    as_of: date | None = None,
    no_reading: str | None = None,
) -> dict[str, Any]:
    """Build the report for one company, compared with the given peers.

    `no_reading` says why the news wasn't read, if it wasn't.
    """
    today = as_of or datetime.now(UTC).date()
    market = load_market(cache, [ticker, MARKET], end=today)
    profile = load_profile(cache, ticker)
    financials = load_financials(cache, ticker, today)
    price = float(market.last_close[-1, 0])
    company = Company(ticker, profile.name, price, financials)
    sector = sector_of(profile.sic)
    finance = sector == FINANCE

    warnings: list[str] = []
    others = []
    names = _names(cache)
    for peer in peers:
        try:
            others.append(_peer(cache, peer, names.get(peer, peer), today))
        except NotCachedError:
            warnings.append(f"{peer} is left out of the comparison: its data isn't available")
        except DataError as error:
            warnings.append(f"{peer} is left out of the comparison: {error}")
    if today - financials.latest.end > timedelta(days=200):
        warnings.append(
            f"The latest figures are from {financials.latest.end}, which is unusually old."
        )
    if not finance and not financials.debt_known:
        warnings.append(
            "Part of its debt is missing from the SEC's data. It pays more interest than the debt "
            "found here could cost. Its enterprise value is too low, and its value in the cash "
            "flow model is too high."
        )

    risk_free, beta = _market_risk(cache, market, today, warnings)
    known = [f for f in profile.filings if f.filed <= today]
    checks = check_quality(financials.years, known, today, finance)
    snapshot = _snapshot(company, profile, sector, market)
    comps = compare(company, others, finance)
    street = cache.read_opinion(STREET, ticker)
    valuation = _valuation(company, risk_free, beta, finance, street, comps)
    sentiment = build_sentiment(cache, ticker, today, no_reading)
    required = risk_free + beta * dcf.EQUITY_PREMIUM
    target = set_target(
        Inputs(
            price=price,
            dividend_yield=snapshot["dividend_yield"],
            cost_of_equity=required,
            street=street,
            peers=[(other.price, cache.read_opinion(STREET, other.ticker)) for other in others],
            comps=comps,
            cash_flow_value=None if valuation["reason"] else valuation["result"]["per_share"],
            past_growth=financials.growth(),
            news=sentiment.get("score"),
        ),
        own_multiples(cache, ticker, today),
        finance,
    )
    rating = rate(
        cache,
        ticker,
        {one.ticker: one.price for one in (company, *others)},
        financials,
        checks,
        target,
        required,
        snapshot["dividend_yield"],
        sentiment.get("score"),
        finance,
        today,
    )
    report = {
        "schema": SCHEMA,
        "ticker": ticker,
        "name": profile.name,
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "as_of": today,
        "snapshot": snapshot,
        "prices": _prices(market),
        "valuation": valuation,
        "comps": comps,
        "business": {
            "latest": _figures(financials.latest),
            "years": [_figures(year) for year in financials.years],
            "breakdowns": load_breakdowns(cache, profile, today),
        },
        "filings": build_filings(
            cache, profile, ticker, financials, load_splits(cache, ticker), today, checks
        ),
        "rating": rating,
        "street": build_street(cache, ticker, price, today),
        "sentiment": sentiment,
        "warnings": warnings,
    }
    clean: dict[str, Any] = to_json(report)
    return clean


def _names(cache: Cache) -> dict[str, str]:
    if not cache.has_frame(INDUSTRIES):
        return {}
    table = cache.read_frame(INDUSTRIES)
    return dict(zip(table["ticker"], table["name"], strict=True))


def _peer(cache: Cache, ticker: str, name: str, today: date) -> Company:
    prices = cache.read_prices([ticker])
    known = prices[prices["date"] <= pd.Timestamp(today)]
    if known.empty or known["date"].iloc[-1] < pd.Timestamp(today) - pd.Timedelta(days=14):
        raise DataError("it has no recent price")
    return Company(
        ticker, name, float(known["close"].iloc[-1]), load_financials(cache, ticker, today)
    )


# Snapshot


def _snapshot(company: Company, profile: Profile, sector: str, market: Market) -> dict[str, Any]:
    year = market.dates >= market.dates[-1] - np.timedelta64(365, "D")
    scale = (market.split_factor / market.split_factor[-1])[year, 0]
    index = market.window("close", 0, len(market.dates), anchor=None)
    before = int(np.argmax(year))
    gains = market.last_close[-1] * market.return_factor[-1] / index[before] - 1
    dividends = float((market.dividend[year, 0] * scale).sum())
    return {
        "price": company.price,
        "price_date": str(market.dates[-1]),
        "sector": sector,
        "industry": profile.industry,
        "exchange": profile.exchange,
        "shares": company.financials.shares,
        "low": float(np.nanmin(market.low[year, 0] * scale)),
        "high": float(np.nanmax(market.high[year, 0] * scale)),
        "return_year": float(gains[0]),
        "market_return_year": float(gains[1]),
        "dividend_yield": dividends / company.price,
        "period_end": company.financials.latest.end,
        "multiples": asdict(company.multiples()),
        "debt": company.financials.debt,
        "cash": company.financials.cash,
    }


def _prices(market: Market) -> dict[str, Any]:
    """Return total return series for the chart, both starting at 100."""
    first = int(
        np.searchsorted(market.dates, market.dates[-1] - np.timedelta64(365 * _CHART_YEARS, "D"))
    )
    index = (market.last_close * market.return_factor)[first:]
    started = int(np.argmax(np.isfinite(index).all(axis=1)))
    index = index[started:]
    dates = pd.DatetimeIndex(market.dates[first + started :])
    ours, theirs = (pd.Series(index[:, i] / index[0, i] * 100, index=dates) for i in (0, 1))
    return {
        "dates": [day.date() for day in dates],
        "company": rounded(ours),
        "market": rounded(theirs),
    }


# Valuation


def _market_risk(
    cache: Cache, market: Market, today: date, warnings: list[str]
) -> tuple[float, float]:
    """Return the risk-free rate and the company's beta."""
    risk_free = treasury_yield(cache, today)
    if risk_free is None:
        risk_free = dcf.DEFAULT_YIELD
        warnings.append("No Treasury yield was available, so the risk-free rate is taken as 4%.")
    beta = measure_beta(market)
    if beta is None:
        beta = 1.0
        warnings.append("There is less than a year of prices, so its beta is taken as 1.")
    return risk_free, beta


def _valuation(
    company: Company,
    risk_free: float,
    beta: float,
    finance: bool,
    street: dict[str, Any] | None,
    comps: dict[str, Any],
) -> dict[str, Any]:
    financials = company.financials
    if finance:
        return {
            "reason": "The cash flow model isn't used for banks, insurers, funds and property "
            "trusts. Borrowing is part of how they operate, so their free cash flow says little. "
            "Their price is better compared with earnings and book value."
        }
    start = dcf.starting_point(financials)
    if start is None:
        return {"reason": "The filings don't give both revenue and operating income."}
    tax = dcf.usual_tax_rate(financials)
    cap = company.price * financials.shares
    capital = dcf.cost_of_capital(financials, cap, beta, risk_free, tax)
    known = [row["ev_ebitda"] for row in comps["rows"] if row["ev_ebitda"]]
    multiple = comps["median"]["ev_ebitda"] if len(known) >= _LEAST_MULTIPLES else None
    base = dcf.default_assumptions(financials, capital, street, multiple)
    return {
        "reason": None,
        "capital": asdict(capital),
        "start": asdict(start),
        "sources": {
            "growth": dcf.expected_growth(financials, street) is not None,
            "multiple": multiple,
        },
        **value_under(start, base, company.price),
        "scenarios": [
            {"name": name, "assumptions": asdict(a), "per_share": dcf.value(start, a).per_share}
            for name, a in dcf.scenarios(financials, base).items()
        ],
    }


def value_under(start: dcf.Start, assumptions: dcf.Assumptions, price: float) -> dict[str, Any]:
    """Return the part of the valuation that depends on the chosen assumptions."""
    rates, growths, grid = dcf.sensitivity(start, assumptions)
    return {
        "assumptions": asdict(assumptions),
        "result": asdict(dcf.value(start, assumptions)),
        "sensitivity": {"rates": rates, "growths": growths, "values": grid},
        "implied_growth": dcf.implied_growth(start, assumptions, price),
    }


def measure_beta(market: Market) -> float | None:
    """Return beta to the market from five years of weekly returns, moved a third towards one.

    Estimates tend to be too extreme, and this is the usual correction (Blume, 1975).
    """
    index = pd.DataFrame(
        market.last_close * market.return_factor, index=pd.DatetimeIndex(market.dates)
    )
    weekly = index.resample("W-FRI").last().pct_change(fill_method=None).dropna()
    weekly = weekly.iloc[-_BETA_WEEKS:]
    if len(weekly) < _LEAST_WEEKS:
        return None
    covariance = np.cov(weekly[0], weekly[1])
    return float(2 / 3 * covariance[0, 1] / covariance[1, 1] + 1 / 3)


# Business


def _figures(year: Year) -> dict[str, Any]:
    """Return one year's figures with the ratios analysts look at."""
    free_cash = year.free_cash_flow
    return asdict(year) | {
        "free_cash_flow": free_cash,
        "gross_margin": ratio(year.gross_profit, year.revenue),
        "operating_margin": _margin(year.operating_income, year.revenue),
        "net_margin": _margin(year.net_income, year.revenue),
        "cash_conversion": ratio(free_cash, year.net_income),
        "return_on_equity": ratio(year.net_income, year.equity),
        "capex_share": ratio(year.capex, year.revenue),
    }


def _margin(income: float | None, revenue: float | None) -> float | None:
    share = ratio(income, revenue)
    return share if share is not None and share <= 1 else None  # As in `Multiples`.


def breakdown_files(filing: Filing) -> tuple[str, list[str]]:
    """Return the names of a filing's XBRL data, and of the files that may hold its labels."""
    base = filing.document.rpartition(".")[0]
    return f"{base}_htm.xml", [f"{base}_lab.xml", f"{base}.xsd"]


def breakdown_filings(profile: Profile, today: date) -> list[Filing]:
    """Return the annual reports to read. Each covers three years, so every other one is enough."""
    return profile.of_form("10-K", before=today)[:3:2]


def load_breakdowns(cache: Cache, profile: Profile, today: date) -> list[dict[str, Any]]:
    """Combine the revenue splits of several annual reports. Newer reports win."""
    splits: dict[tuple[str, date], Breakdown] = {}
    labels: dict[str, str] = {}
    for filing in breakdown_filings(profile, today):
        instance, label_files = breakdown_files(filing)
        content = cache.read_document(filing.cik, filing.accession, instance)
        if content is None:
            continue
        for split in parse_breakdowns(content):
            splits.setdefault((split.axis, split.year_end), split)
        for name in label_files:
            found = cache.read_document(filing.cik, filing.accession, name)
            if found:
                labels = parse_labels(found) | labels
    tables = []
    for axis in ("segment", "product", "region"):
        chosen = sorted((s for s in splits.values() if s.axis == axis), key=lambda s: s.year_end)
        chosen = chosen[-_BREAKDOWN_YEARS:]
        if not chosen:
            continue
        members = dict.fromkeys(name for split in reversed(chosen) for name in split.parts)
        latest = chosen[-1].parts
        rows = [
            {"name": _label(name, labels), "values": [split.parts.get(name) for split in chosen]}
            for name in sorted(members, key=lambda name: -latest.get(name, 0.0))
        ]
        tables.append(
            {
                "axis": axis,
                "years": [split.year_end for split in chosen],
                "totals": [split.total for split in chosen],
                "rows": rows,
            }
        )
    return tables


def _label(member: str, labels: dict[str, str]) -> str:
    if member in _PLACES:
        return _PLACES[member]
    text = labels.get(member) or plain_name(member)
    text = text.removesuffix(" Segment")
    return text.title() if text.isupper() and len(text) > 4 else text
