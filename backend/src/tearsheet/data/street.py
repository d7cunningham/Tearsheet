"""What analysts and short sellers think of a company, and recent headlines about it.

It all comes from Yahoo Finance, which republishes the ratings, targets and estimates of brokers.
The research notes themselves are only for the brokers' clients.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Protocol

import numpy as np
import pandas as pd
import yfinance as yf

from tearsheet.data.errors import ProviderError

_MOST_ACTIONS = 30
_MOST_NEWS = 40
_PERIODS = {"0q": "This quarter", "+1q": "Next quarter", "0y": "This year", "+1y": "Next year"}


class StreetProvider(Protocol):
    """A source of analyst data."""

    def fetch(self, ticker: str, *, full: bool) -> dict[str, Any]:
        """Return the main figures, and with `full` also the details behind them."""
        ...


class YahooStreet:
    """Analyst data from Yahoo Finance, through the unofficial `yfinance` package."""

    def fetch(self, ticker: str, *, full: bool) -> dict[str, Any]:
        """Return the main figures, and with `full` also the details behind them."""
        source = yf.Ticker(ticker)
        try:
            info = source.info
        except Exception as error:  # yfinance raises many undocumented types.
            raise ProviderError(f"{ticker}: no analyst data from Yahoo ({error})") from error
        if not info or info.get("quoteType") is None:
            raise ProviderError(f"{ticker}: Yahoo has no analyst data")
        found = main_figures(info, _try(lambda: source.eps_trend))
        if full:
            found |= {
                "counts": rating_counts(_try(lambda: source.recommendations)),
                "actions": analyst_actions(_try(lambda: source.upgrades_downgrades)),
                "estimates": estimates(
                    _try(lambda: source.earnings_estimate), _try(lambda: source.revenue_estimate)
                ),
                "surprises": surprises(_try(lambda: source.earnings_history)),
                "next_earnings": next_earnings(_try(lambda: source.calendar)),
                "industry": info.get("industry"),
                "industry_companies": _try(
                    lambda: [str(t) for t in yf.Industry(info["industryKey"]).top_companies.index]
                )
                or [],
                "news": headlines(_try(lambda: source.get_news(count=_MOST_NEWS))),
            }
        return found


def _try(fetch: Callable[[], Any]) -> Any:  # noqa: ANN401
    """Return None instead of failing, as small companies lack many of these."""
    try:
        return fetch()
    except Exception:
        return None


def main_figures(info: dict[str, Any], trend: pd.DataFrame | None) -> dict[str, Any]:
    """Pick out the consensus. Estimates in another currency than the price are left out."""
    same = info.get("currency") == (info.get("financialCurrency") or info.get("currency"))
    now, before = (
        _cell(trend, "+1y", column) if same else None for column in ("current", "90daysAgo")
    )
    analysts = _number(info.get("numberOfAnalystOpinions"))
    return {
        "fetched": datetime.now(UTC).isoformat(timespec="seconds"),
        "eps_this_year": _number(info.get("epsCurrentYear")) if same else None,
        "eps_next_year": _number(info.get("forwardEps")) if same else None,
        "eps_revised_from": before if now is not None else None,
        "eps_revised_to": now if before is not None else None,
        "target": _number(info.get("targetMeanPrice")),
        "target_low": _number(info.get("targetLowPrice")),
        "target_high": _number(info.get("targetHighPrice")),
        # From 1, strong buy, to 5, strong sell.
        "rating": _number(info.get("recommendationMean")),
        "analysts": int(analysts) if analysts else 0,
        "short_share": _number(info.get("shortPercentOfFloat")),
        "short_days": _number(info.get("shortRatio")),
        "short_shares": _number(info.get("sharesShort")),
        "short_shares_before": _number(info.get("sharesShortPriorMonth")),
    }


def rating_counts(table: pd.DataFrame | None) -> list[dict[str, Any]]:
    """Return how many analysts gave each rating, now and in the months before."""
    if table is None or table.empty:
        return []
    return [
        {
            "months_ago": -int(str(row["period"]).rstrip("m")),
            "buy": int(row["strongBuy"] + row["buy"]),
            "hold": int(row["hold"]),
            "sell": int(row["sell"] + row["strongSell"]),
        }
        for _, row in table.iterrows()
    ]


def analyst_actions(table: pd.DataFrame | None) -> list[dict[str, Any]]:
    """Return the latest change by each named firm, newest first."""
    if table is None or table.empty:
        return []
    names = {"up": "Upgrade", "down": "Downgrade", "init": "New coverage"}
    rows = []
    # A firm that restates its view often would fill the list, so only its newest row is kept.
    newest = table.sort_index(ascending=False)
    newest = newest[~newest["Firm"].duplicated()].head(_MOST_ACTIONS)
    for day, row in newest.iterrows():
        rows.append(
            {
                "day": pd.Timestamp(str(day)).date().isoformat(),
                "firm": str(row["Firm"]),
                "action": names.get(str(row["Action"]), "Unchanged"),
                "rating": _text(row.get("ToGrade")),
                "rating_before": _text(row.get("FromGrade")),
                # Yahoo writes an unknown target as zero.
                "target": _number(row.get("currentPriceTarget")) or None,
                "target_before": _number(row.get("priorPriceTarget")) or None,
            }
        )
    return rows


def estimates(earnings: pd.DataFrame | None, revenue: pd.DataFrame | None) -> list[dict[str, Any]]:
    """Return the consensus for this and the next quarter and year."""
    rows = []
    for period, name in _PERIODS.items():
        row = {
            "period": name,
            "eps": _cell(earnings, period, "avg"),
            "eps_low": _cell(earnings, period, "low"),
            "eps_high": _cell(earnings, period, "high"),
            "eps_growth": _cell(earnings, period, "growth"),
            "revenue": _cell(revenue, period, "avg"),
            "revenue_growth": _cell(revenue, period, "growth"),
            "analysts": _cell(earnings, period, "numberOfAnalysts"),
        }
        if row["eps"] is not None or row["revenue"] is not None:
            rows.append(row)
    return rows


def surprises(table: pd.DataFrame | None) -> list[dict[str, Any]]:
    """Return how recent quarters compared with what analysts expected, newest first."""
    if table is None or table.empty:
        return []
    return [
        {
            "quarter": pd.Timestamp(str(quarter)).date().isoformat(),
            "actual": _number(row["epsActual"]),
            "estimate": _number(row["epsEstimate"]),
            "surprise": _number(row["surprisePercent"]),
        }
        for quarter, row in table.sort_index(ascending=False).iterrows()
        if _number(row["epsActual"]) is not None
    ]


def next_earnings(calendar: dict[str, Any] | None) -> str | None:
    """Return the day of the next results."""
    days = (calendar or {}).get("Earnings Date") or []
    return min(days).isoformat() if days else None


def headlines(items: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Return recent articles with the publisher's own summary, newest first."""
    rows = []
    for item in items or []:
        content = item.get("content") or {}
        title, day = _text(content.get("title")), _text(content.get("pubDate"))
        url = _text((content.get("canonicalUrl") or {}).get("url"))
        if title and day and url and url.startswith("https://"):
            rows.append(
                {
                    "title": title[:300],
                    "summary": (_text(content.get("summary")) or "")[:600],
                    "source": _text((content.get("provider") or {}).get("displayName")) or "",
                    "day": day[:10],
                    "link": url,
                }
            )
    unique = {row["title"]: row for row in reversed(rows)}
    return sorted(unique.values(), key=lambda row: row["day"], reverse=True)


def _cell(table: pd.DataFrame | None, row: str, column: str) -> float | None:
    if table is None or row not in table.index or column not in table.columns:
        return None
    return _number(table.loc[row, column])


def _number(value: Any) -> float | None:  # noqa: ANN401
    try:
        number = float(value)
    except (TypeError, ValueError):  # Yahoo sometimes writes "Infinity" or nothing.
        return None
    return number if np.isfinite(number) else None


def _text(value: Any) -> str | None:  # noqa: ANN401
    return value.strip() or None if isinstance(value, str) else None
