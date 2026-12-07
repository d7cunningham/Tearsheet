"""The check of what Claude writes about a rating and a price target."""

import copy
from pathlib import Path
from typing import Any

import pytest

from tearsheet.data.cache import Cache
from tearsheet.data.claude import Effect, Reasons, Statement
from tearsheet.research.explanation import (
    build_explanation,
    check,
    effects_of,
    facts_of,
    is_explained,
    store_reasons,
)

FACTS = "P/E from 38.6x to 31.3x, worth $1,234, 9% below the price. Debt fell by 7.7 points."
PULLS = {"Valuation": -8.5, "Growth": 4.0, "Momentum": 0.1}

REPORT: dict[str, Any] = {
    "name": "Example Inc",
    "snapshot": {"sector": "Technology", "price": 100.0},
    "rating": {
        "reason": None,
        "rating": "Peer Perform",
        "score": 48.0,
        "held_back": None,
        "target": 95.0,
        "fair_value": 80.0,
        "expected_return": -0.05,
        "cost_of_equity": 0.1,
        "components": [
            {"name": "growth", "label": "Growth", "description": "Revenue", "weight": 0.2,
             "score": 70.0},
            {"name": "valuation", "label": "Valuation", "description": "Return", "weight": 0.8,
             "score": 20.0},
            {"name": "news", "label": "News sentiment", "description": "Headlines", "weight": 0.0,
             "score": None},
        ],
        "measures": [
            {"name": "revenue_growth", "component": "growth", "label": "Revenue growth",
             "value": 0.151, "median": -0.0001, "percentile": 85.0},
        ],
        "methods": [
            {"name": "Cash flow model", "detail": "Base case", "weight": 0.4, "value": 101.0},
            {"name": "Its usual 5-year P/E", "detail": "From 30x", "weight": 0.6, "value": 66.0},
        ],
    },
    "valuation": {"reason": "It is a bank."},
    "street": None,
    "sentiment": {"reason": "Off."},
    "filings": {"quality": [{"status": "ok", "detail": "Fine."}]},
}  # fmt: skip


@pytest.mark.parametrize(
    ("subject", "effect", "text", "kept"),
    [
        ("Valuation", "lowers", "The P/E falls from 38.6x to 31.3 times.", True),
        ("Valuation", "lowers", "It is worth $1,234, or 9 percent less.", True),
        ("Valuation", "lowers", "The P/E falls from 39x.", True),  # Rounded.
        ("Valuation", "lowers", "The P/E falls from 38x.", False),
        ("Valuation", "lowers", "The P/E falls from 38.61x.", False),  # More exact than known.
        ("Valuation", "lowers", "It falls by 38.6%.", False),  # Right number, wrong unit.
        ("Valuation", "raises", "It is cheap.", False),
        ("Momentum", "little effect", "It matters little.", True),
        ("Momentum", "raises", "It helps.", False),
        ("Management", "raises", "The managers are good.", False),
        ("Growth", "raises", "It grows, so investors should buy.", False),
    ],
)
def test_only_what_agrees_with_the_report_is_kept(
    subject: str, effect: Effect, text: str, kept: bool
) -> None:
    found = check([Statement(subject=subject, effect=effect, text=text)], PULLS, 0.5, FACTS)
    assert found == ([text] if kept else [])


def test_negative_numbers_get_a_real_minus() -> None:
    text = "Debt moved by -7.7 points in this 1-year view."
    found = check([Statement(subject="X", effect="raises", text=text)], {"X": 9}, 0.5, "7.7 1")
    assert found == ["Debt moved by \N{MINUS SIGN}7.7 points in this 1-year view."]


def test_effects_follow_from_weights_and_values() -> None:
    pulls, pushes = effects_of(REPORT)
    assert pulls == pytest.approx({"Growth": 4.0, "Valuation": -24.0})
    assert pushes == pytest.approx({"Cash flow model": 0.004, "Its usual 5-year P/E": -0.204})


def test_facts_spell_out_effects_with_the_largest_first() -> None:
    facts = facts_of(REPORT)
    assert facts.index("- Valuation: lowers it. Scores 20.") < facts.index("- Growth: raises it.")
    assert "Revenue growth: +15.1%, peer median +0.0%, better than most" in facts
    assert "- Its usual 5-year P/E: lowers it. $66, 34% below the price." in facts
    assert "- Cash flow model: little effect." in facts
    assert "News sentiment" not in facts


def test_the_model_only_reads_what_it_is_asked_about() -> None:
    """Two components, and one that pulls the other way if those agree."""
    report = copy.deepcopy(REPORT)
    scores = {"Growth": 5.0, "Quality": 12.0, "Momentum": 30.0, "Analysts": 62.0, "News": 55.0}
    report["rating"]["components"] = [
        {"name": n, "label": n, "description": "Text", "weight": 0.2, "score": score}
        for n, score in scores.items()
    ]
    facts = facts_of(report)
    assert [name for name in scores if f"- {name}:" in facts] == ["Growth", "Quality", "Analysts"]


def test_reasons_are_stored_with_their_facts(tmp_path: Path) -> None:
    cache, facts = Cache(tmp_path), facts_of(REPORT)
    assert build_explanation(cache, "AAA", REPORT)["reason"] is not None
    right = Statement(subject="Growth", effect="raises", text="Revenue grew by 15.1%.")
    wrong = Statement(subject="Cash flow model", effect="raises", text="It is worth $999.")
    store_reasons(cache, "AAA", facts, Reasons(rating=[right], valuation=[wrong]), "m", "now")
    assert is_explained(cache, "AAA", facts, "m")
    assert not is_explained(cache, "AAA", facts, "other")
    found = build_explanation(cache, "AAA", REPORT)
    assert (found["rating"], found["valuation"]) == (["Revenue grew by 15.1%."], [])

    changed = copy.deepcopy(REPORT)
    changed["rating"]["target"] = 96.0
    assert not is_explained(cache, "AAA", facts_of(changed), "m")
    store_reasons(cache, "AAA", facts, Reasons(rating=[], valuation=[wrong]), "m", "now")
    assert "didn't match" in build_explanation(cache, "AAA", REPORT)["reason"]
