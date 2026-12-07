"""What others think of a company: analysts, the press and other investors."""

from collections.abc import Sequence
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any

from tearsheet.data.cache import Cache
from tearsheet.data.claude import Reading
from tearsheet.data.reddit import mentions_of
from tearsheet.research.financials import ratio

STREET, NEWS = "street", "news"

_STANCES = {
    "very negative": -2,
    "negative": -1,
    "neutral": 0,
    "positive": 1,
    "very positive": 2,
}
LEAST_ITEMS = 3
_HALF_LIFE = 14
_CAUTION = 3
_FRESH_TARGETS = 90
_REREAD_AFTER = timedelta(days=1)


def street_measures(street: dict[str, Any] | None, price: float) -> dict[str, float | None]:
    """Return the figures of the consensus that can be compared between companies."""
    if not street or street["analysts"] < 1:
        return {"rating": None, "upside": None, "revision": None}
    before, now = street["eps_revised_from"], street["eps_revised_to"]
    target = street["target"]
    return {
        "rating": street["rating"],
        "upside": target / price - 1 if target else None,
        # Relative to the price, so that it also works for estimates around zero.
        "revision": None if now is None or before is None else (now - before) / price,
    }


def latest_by_firm(actions: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep each firm's newest action, so a firm that restates its view often counts once."""
    seen: set[str | None] = set()
    kept = []
    for row in sorted(actions, key=lambda row: row["day"], reverse=True):
        if row.get("firm") not in seen:
            seen.add(row.get("firm"))
            kept.append(row)
    return kept


def build_street(cache: Cache, ticker: str, price: float, today: date) -> dict[str, Any] | None:
    """Build the part about analysts and other investors, or None without any data."""
    street = cache.read_opinion(STREET, ticker)
    if street is None:
        return None
    # A company that was only ever a peer has no details.
    details: dict[str, Any] = {
        "counts": [],
        "actions": [],
        "estimates": [],
        "surprises": [],
        "next_earnings": None,
    }
    figures = details | {
        key: value for key, value in street.items() if key not in ("news", "industry_companies")
    }
    actions = latest_by_firm(street.get("actions", []))
    recent = [
        row["target"]
        for row in actions
        if row["target"] and (today - date.fromisoformat(row["day"])).days <= _FRESH_TARGETS
    ]
    changed = ratio(street["short_shares"], street["short_shares_before"])
    return figures | {
        "actions": actions,
        "upside": street_measures(street, price)["upside"],
        "recent_targets": len(recent),
        # The median, so that one firm far from the rest doesn't move it much.
        "recent_target": median(recent) if recent else None,
        "short_change": None if changed is None else changed - 1,
        "reddit": mentions_of(cache, ticker),
    }


def store_reading(
    cache: Cache,
    ticker: str,
    news: Sequence[dict[str, Any]],
    reading: Reading,
    model: str,
    now: str,
) -> None:
    """Keep what the model said, next to the headlines it read."""
    cache.write_opinion(
        NEWS,
        ticker,
        {"created": now, "model": model, "news": list(news), "reading": reading.model_dump()},
    )


def is_read(
    cache: Cache, ticker: str, news: Sequence[dict[str, Any]], model: str, now: datetime
) -> bool:
    """Whether a reading can be used again, as another would cost money and change little.

    That is for a day, or for as long as the headlines stay the same.
    """
    stored = cache.read_opinion(NEWS, ticker)
    if stored is None or stored["model"] != model:
        return False
    recent = now - datetime.fromisoformat(stored["created"]) < _REREAD_AFTER
    return recent or stored["news"] == list(news)


def build_sentiment(
    cache: Cache, ticker: str, today: date, reason: str | None = None
) -> dict[str, Any]:
    """Score the news from the model's labels. `reason` says why there is no current reading."""
    stored = cache.read_opinion(NEWS, ticker)
    if reason is not None or stored is None:
        return {"reason": reason or "No recent headlines were found."}
    reading = Reading(**stored["reading"])
    news = stored["news"]
    # The model could number an item twice, or make one up.
    labels = {j.item: j for j in reading.judgements if 1 <= j.item <= len(news)}
    items = [
        row | {"number": number, "stance": labels[number].stance}
        for number, row in enumerate(news, 1)
        if number in labels and number in reading.about_company
    ]
    if len(items) < LEAST_ITEMS:
        return {"reason": f"Only {len(items)} recent headlines were about the company itself."}
    known = {item["number"] for item in items}

    def points(found: Sequence[Any]) -> list[dict[str, Any]]:
        rows = [
            {"text": p.text, "items": sorted({i for i in p.items if i in known})} for p in found
        ]
        return [row for row in rows if row["items"]]  # Nothing without a source.

    values = [_STANCES[item["stance"]] for item in items]
    return {
        "reason": None,
        "score": news_score(list(zip([i["day"] for i in items], values, strict=True)), today),
        "positive": sum(value > 0 for value in values),
        "neutral": sum(value == 0 for value in values),
        "negative": sum(value < 0 for value in values),
        "summary": reading.summary,
        "positives": points(reading.positives),
        "concerns": points(reading.concerns),
        "items": items,
        "read": len(news),
        "model": stored["model"],
        "created": stored["created"],
    }


def news_score(items: Sequence[tuple[str, int]], today: date) -> float:
    """Turn labels from -2 to 2 into a score from 0 to 100, with 50 as neutral.

    An item counts half as much every two weeks. A few items move the score less than many that
    agree, as if there were three more neutral ones.
    """
    weights: list[float] = [
        0.5 ** (max(0, (today - date.fromisoformat(day)).days) / _HALF_LIFE) for day, _ in items
    ]
    total = sum(weight * value for weight, (_, value) in zip(weights, items, strict=True))
    return float(50 + 25 * total / (sum(weights) + _CAUTION))
