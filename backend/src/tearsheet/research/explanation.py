"""The reasons for a rating and a price target in words, written by Claude and checked here.

Claude gets the figures of the report and nothing else. It says for each sentence which component or
method it is about and which way that pulls. A sentence is left out if that is wrong, if it has a
number that isn't in the report, or if it sounds like advice.
"""

import re
from collections.abc import Sequence
from typing import Any

from tearsheet.data.cache import Cache
from tearsheet.data.claude import Effect, Reasons, Statement
from tearsheet.research.reasons import show
from tearsheet.research.score import BY_NAME

REASONS = "reasons"
PRICE = "Price"

_BETTER = 60.0
# Pulls on the score in points, and on the target relative to the price, that aren't worth a word.
_LITTLE_SCORE, _LITTLE_VALUE = 0.5, 0.005

_NUMBER = re.compile(
    r"(?P<money>\$)?(?P<number>\d[\d,]*(?:\.\d+)?)"
    r"(?:\s*(?P<unit>%|percent\b|x\b|times\b|trillion\b|billion\b|million\b))?",
    re.IGNORECASE,
)
_MINUS = re.compile(r"(?<![\w.,])-(?=\$?\d)")
_SAME_UNIT = {"percent": "%", "times": "x"}
_ADVICE = re.compile(r"\b(you|your|investors) (should|could|may want to|might want to)\b", re.I)
_VERBS: dict[Effect, str] = {
    "raises": "raises it",
    "lowers": "lowers it",
    "little effect": "little effect",
}


def effects_of(report: dict[str, Any]) -> tuple[dict[str, float], dict[str, float]]:
    """Return how far each component pulls the score, and each method the target, from neutral.

    For the score that is in points from a typical company, and for the target in parts of the
    price.
    """
    rating, price = report["rating"], report["snapshot"]["price"]
    parts = {
        part["label"]: part["weight"] * (part["score"] - 50)
        for part in rating["components"]
        if part["score"] is not None
    }
    methods = {m["name"]: m["weight"] * (m["value"] / price - 1) for m in rating["methods"]}
    return parts, methods


def _effect(pull: float, little: float) -> Effect:
    if abs(pull) < little:
        return "little effect"
    return "raises" if pull > 0 else "lowers"


def facts_of(report: dict[str, Any]) -> str:
    """Write out what the rating and the target of a report rest on, for a model to read.

    Comparisons are spelled out, so that the model never has to calculate.
    """
    rating, price = report["rating"], report["snapshot"]["price"]
    pulls, pushes = effects_of(report)
    lines = [
        f"Company: {report['name']}, {report['snapshot']['sector']}",
        f"Price: ${price:,.2f}",
        f"Rating: {rating['rating']}, from a score of {rating['score']:.1f} out of 100. "
        "60 and up is Outperform, 40 and below is Underperform.",
        rating["held_back"] or "",
        f"12-month price target: ${rating['target']:,.0f}, {_against(rating['target'], price)}",
        "",
        "Components and their effect on the score. Each has its own score from 0 to 100, where 50 "
        "is a typical similar company:",
    ]
    known = [part for part in rating["components"] if part["score"] is not None]
    for part in sorted(known, key=lambda part: -abs(pulls[part["label"]])):
        effect = _effect(pulls[part["label"]], _LITTLE_SCORE)
        lines.append(
            f"- {part['label']}: {_VERBS[effect]}. Scores {part['score']:.0f}. "
            f"{part['description']}."
        )
        if part["name"] == "valuation":
            lines.append(
                f"  - Expected return to the target with dividends: "
                f"{_signed(rating['expected_return'])}, against the "
                f"{_signed(rating['cost_of_equity'])} that investors require for the risk"
            )
        for m in rating["measures"]:
            if m["component"] != part["name"] or m["value"] is None or m["name"] not in BY_NAME:
                continue
            measure = BY_NAME[m["name"]]
            middle = "" if m["median"] is None else f", peer median {show(measure, m['median'])}"
            place = "" if m["percentile"] is None else f", {_place(m['percentile'])}"
            lines.append(f"  - {m['label']}: {show(measure, m['value'])}{middle}{place}")
    lines += ["", "Methods and their effect on the target, with the value each gives in 12 months:"]
    for method in sorted(rating["methods"], key=lambda method: -abs(pushes[method["name"]])):
        effect = _effect(pushes[method["name"]], _LITTLE_VALUE)
        lines.append(
            f"- {method['name']}: {_VERBS[effect]}. ${method['value']:,.0f}, "
            f"{_against(method['value'], price)}. {method['detail']}."
        )
    lines += _model(report["valuation"])
    lines += _others(report)
    return "\n".join(lines)


def _model(valuation: dict[str, Any]) -> list[str]:
    if valuation["reason"] is not None:
        return ["", f"Cash flow model: not used. {valuation['reason']}"]
    a = valuation["assumptions"]
    lines = [
        "",
        f"Cash flow model: revenue grows {_signed(a['first_growth'])} in year one, "
        f"{_signed(a['second_growth'])} in year two and {_signed(a['growth'])} a year in years "
        f"three to five. Operating margin goes from {valuation['start']['margin']:.1%} now to "
        f"{a['margin']:.1%}. Discount rate {a['wacc']:.1%}.",
    ]
    if valuation["implied_growth"] is not None:
        lines.append(
            "What today's price already assumes: under this model, it is only justified if revenue "
            f"grows {_signed(valuation['implied_growth'])} a year for five years."
        )
    return lines


def _others(report: dict[str, Any]) -> list[str]:
    lines = []
    street, sentiment = report["street"], report["sentiment"]
    if street and street["target"]:
        lines.append(
            f"Wall Street: {street['analysts']} analysts, average target ${street['target']:,.0f}, "
            f"{_against(street['target'], report['snapshot']['price'])}."
        )
        if street["rating"]:
            lines[-1] += (
                f" Average rating {street['rating']:.1f}, from 1, strong buy, to 5, strong sell."
            )
    if sentiment["reason"] is None:
        lines.append(f"News summary: {sentiment['summary']}")
    flags = [c["detail"] for c in report["filings"]["quality"] if c["status"] == "flag"]
    lines += [f"Earnings quality flag, not part of the score: {detail}" for detail in flags]
    return ["", *lines] if lines else []


def _against(value: float, price: float) -> str:
    change = value / price - 1
    return f"{abs(change):.0%} {'below' if change < 0 else 'above'} the price"


def _signed(value: float) -> str:
    return f"{value:z.1%}".replace("-", "\N{MINUS SIGN}")


def _place(percentile: float) -> str:
    if percentile > _BETTER:
        return "better than most"
    return "worse than most" if percentile < 100 - _BETTER else "about typical"


def store_reasons(
    cache: Cache, ticker: str, facts: str, reasons: Reasons, model: str, now: str
) -> None:
    """Keep what the model wrote, next to the facts it was given."""
    cache.write_opinion(
        REASONS,
        ticker,
        {"created": now, "model": model, "facts": facts, "reasons": reasons.model_dump()},
    )


def is_explained(cache: Cache, ticker: str, facts: str, model: str) -> bool:
    """Whether these facts were already explained, as doing it again would cost money."""
    stored = cache.read_opinion(REASONS, ticker)
    return stored is not None and stored["facts"] == facts and stored["model"] == model


def build_explanation(cache: Cache, ticker: str, report: dict[str, Any]) -> dict[str, Any]:
    """Return the sentences on the rating and on the valuation that agree with the report."""
    stored = cache.read_opinion(REASONS, ticker)
    if stored is None:
        return {"reason": "Not written yet."}
    reasons, facts = Reasons(**stored["reasons"]), stored["facts"]
    pulls, pushes = effects_of(report)
    rating = check(reasons.rating, pulls, _LITTLE_SCORE, facts)
    valuation = check(reasons.valuation, pushes, _LITTLE_VALUE, facts)
    if not rating and not valuation:
        return {"reason": "What the AI wrote didn't match the report, so it isn't shown."}
    return {"reason": None, "rating": rating, "valuation": valuation, "model": stored["model"]}


def check(
    statements: Sequence[Statement], pulls: dict[str, float], little: float, facts: str
) -> list[str]:
    """Return the sentences whose subject, effect and numbers are all right."""
    known = _numbers(facts)
    return [
        _MINUS.sub("\N{MINUS SIGN}", statement.text.strip())
        for statement in statements
        if (
            statement.subject == PRICE
            or (
                statement.subject in pulls
                and statement.effect == _effect(pulls[statement.subject], little)
            )
        )
        and not _ADVICE.search(statement.text)
        and all(_is_known(number, known) for number in _numbers(statement.text))
    ]


_Number = tuple[float, int, str]


def _numbers(text: str) -> list[_Number]:
    """Return every number with its decimals and its unit."""
    found = []
    for match in _NUMBER.finditer(text):
        digits = match["number"].replace(",", "")
        unit = (match["unit"] or "").lower()
        unit = (match["money"] or "") + _SAME_UNIT.get(unit, unit)
        found.append((float(digits), len(digits.partition(".")[2]), unit))
    return found


def _is_known(number: _Number, known: list[_Number]) -> bool:
    """Whether the facts have this number, perhaps with more decimals."""
    value, decimals, unit = number
    return any(
        unit == other_unit and decimals <= other_decimals
        and abs(value - other) <= 0.5 * 10**-decimals + 1e-9
        for other, other_decimals, other_unit in known
    )  # fmt: skip
