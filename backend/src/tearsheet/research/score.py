"""The investibility score: what goes into it, and how it is added up.

Every measure becomes a percentile within the company's sector. A component is the average of its
measures, and the score is the weighted average of the components. The weights were fixed before any
test was run, and nothing here was tuned to past returns.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd

Format = Literal["percent", "points", "times", "number"]


@dataclass(frozen=True)
class Component:
    """One part of the score."""

    name: str
    label: str
    weight: float
    description: str


@dataclass(frozen=True)
class Measure:
    """One figure. `better` says which direction earns a high percentile.

    `applies` says whether it is used for banks, insurers and property companies, for all others, or
    for both.
    """

    name: str
    component: str
    label: str
    better: Literal["high", "low"]
    applies: Literal["all", "finance", "others"]
    format: Format
    description: str


ATTENTION = "attention"

COMPONENTS = (
    Component("valuation", "Valuation", 0.18, "Profit and cash flow for the price paid"),
    Component("quality", "Quality", 0.18, "Profit for the assets used, and whether it is cash"),
    Component("growth", "Growth", 0.18, "Revenue and profit against earlier years"),
    Component("momentum", "Momentum", 0.18, "Return over the past year, without the latest month"),
    Component(
        "health", "Financial health", 0.18, "Debt, its direction and the cost of carrying it"
    ),
    Component("tone", "Filing tone", 0.10, "Wording of the latest annual report"),
)
# Left out unless asked for, because its value is unproven.
EXPERIMENTAL = Component(
    ATTENTION, "Consumer attention", 0.10, "Readers of its Wikipedia article against a year earlier"
)

MEASURES = (
    Measure("earnings_yield", "valuation", "Earnings yield", "high", "all", "percent",
            "Net income / market value"),
    Measure("cash_yield", "valuation", "Free cash flow yield", "high", "others", "percent",
            "Free cash flow / market value"),
    Measure("ebitda_yield", "valuation", "EBITDA yield", "high", "others", "percent",
            "EBITDA / enterprise value"),
    Measure("book_yield", "valuation", "Book value yield", "high", "finance", "percent",
            "Equity / market value"),
    Measure("gross_profitability", "quality", "Gross profit on assets", "high", "others", "percent",
            "Gross profit / total assets"),
    Measure("return_on_equity", "quality", "Return on equity", "high", "all", "percent",
            "Net income / equity"),
    Measure("return_on_assets", "quality", "Return on assets", "high", "finance", "percent",
            "Net income / total assets"),
    Measure("cash_backing", "quality", "Cash backing of profit", "high", "others", "percent",
            "(Operating cash flow - net income) / total assets"),
    Measure("revenue_growth", "growth", "Revenue growth", "high", "all", "percent",
            "Last twelve months against the twelve before"),
    Measure("revenue_growth_3y", "growth", "Revenue growth over three years", "high", "all",
            "percent", "Yearly rate"),
    Measure("profit_change", "growth", "Profit change on assets", "high", "all", "percent",
            "Change in net income over a year / total assets"),
    Measure("return_12m", "momentum", "Twelve-month return", "high", "all", "percent",
            "From twelve months ago to one month ago, with dividends"),
    Measure("return_6m", "momentum", "Six-month return", "high", "all", "percent",
            "From six months ago to one month ago, with dividends"),
    Measure("debt_to_assets", "health", "Debt to assets", "low", "others", "percent",
            "Borrowings / total assets"),
    Measure("debt_change", "health", "Change in debt to assets", "low", "others", "points",
            "Against a year earlier"),
    Measure("interest_cover", "health", "Interest cover", "high", "others", "times",
            "Operating income / interest expense"),
    Measure("equity_to_assets", "health", "Equity to assets", "high", "finance", "percent",
            "Equity / total assets"),
    Measure("negative_words", "tone", "Negative words", "low", "all", "percent",
            "Share of words in the latest 10-K"),
    Measure("negative_change", "tone", "Change in negative words", "low", "all", "percent",
            "Relative to the 10-K before"),
    Measure("uncertainty_change", "tone", "Change in uncertainty words", "low", "all", "percent",
            "Relative to the 10-K before"),
    Measure("attention_change", ATTENTION, "Change in attention", "high", "all", "percent",
            "Article views in the latest three months against a year earlier"),
)  # fmt: skip

BY_NAME = {measure.name: measure for measure in MEASURES}
LEAST_PEERS = 5
LEAST_WEIGHT = 0.6


def weights(*, attention: bool = False, without: str | None = None) -> dict[str, float]:
    """Return the weight of each component."""
    parts = [*COMPONENTS, EXPERIMENTAL] if attention else list(COMPONENTS)
    return {part.name: part.weight for part in parts if part.name != without}


@dataclass(frozen=True)
class Scores:
    """Scores of a group of companies, indexed like the table they came from.

    `percentiles` has a column for each measure, and `parts` one for each component. `total` is the
    score. `standing` is the percentile of the score within the sector. All are from 0 to 100.
    """

    percentiles: pd.DataFrame
    parts: pd.DataFrame
    total: pd.Series
    standing: pd.Series


def percentile_in(values: pd.DataFrame, groups: pd.Series) -> pd.DataFrame:
    """Rank every column within its group, from 0 to 100, with the middle of the group at 50.

    Groups with fewer than `LEAST_PEERS` values are left empty.
    """
    grouped = values.groupby(groups)
    count = grouped.transform("count")
    return ((grouped.rank() - 0.5) / count * 100).where(count >= LEAST_PEERS)


def score(table: pd.DataFrame, weight: Mapping[str, float]) -> Scores:
    """Score companies against the others in their sector.

    `table` has a `sector`, whether it is `finance`, and a column per measure. If it covers several
    days it also has a `day`, and companies are only compared with others on the same day.
    """
    groups = table["sector"]
    if "day" in table:
        groups = table["day"].astype(str) + groups
    directed = pd.DataFrame(index=table.index)
    for measure in MEASURES:
        values = table[measure.name].astype(float).replace([np.inf, -np.inf], np.nan)
        if measure.applies != "all":
            values = values.where(table["finance"] == (measure.applies == "finance"))
        directed[measure.name] = values if measure.better == "high" else -values
    percentiles = percentile_in(directed, groups)
    parts = pd.DataFrame(index=table.index)
    for component in (*COMPONENTS, EXPERIMENTAL):
        names = [m.name for m in MEASURES if m.component == component.name]
        known = percentiles[names]
        expected = sum(
            (table["finance"] if BY_NAME[n].applies == "finance" else
             ~table["finance"] if BY_NAME[n].applies == "others" else
             pd.Series(True, index=table.index)).astype(int)
            for n in names
        )  # fmt: skip
        # One figure out of three says too little about the component.
        parts[component.name] = known.mean(axis=1).where(known.count(axis=1) * 2 >= expected)

    share = pd.Series(weight)
    used = parts[list(weight)]
    present = used.notna().mul(share).sum(axis=1)
    total = (used.mul(share).sum(axis=1) / present.where(present > 0)).where(
        present >= LEAST_WEIGHT * share.sum()
    )
    standing = percentile_in(total.to_frame("score"), groups)["score"]
    return Scores(percentiles, parts, total, standing)
