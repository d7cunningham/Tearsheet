"""Sectors and similar companies, from the Fama-French 12 industry definitions.

The SEC gives every company a four-digit industry code (SIC). Grouping them this way is standard in
academic finance and, unlike commercial sector schemes, free and published.
"""

from bisect import bisect_right
from collections.abc import Collection

import numpy as np
import pandas as pd

FINANCE = "Finance"
OTHER = "Other"

_ENOUGH = 4
# Preferred shares, warrants and units are named after the company, but have their own price.
_NOT_SHARES = r"-(?:P[A-Z]?|WT?|WS|UN?|RT?)$"

_RANGES: dict[str, str] = {
    "Consumer non-durables": "100-999 2000-2399 2700-2749 2770-2799 3100-3199 3940-3989",
    "Consumer durables": "2500-2519 2590-2599 3630-3659 3710-3711 3714-3714 3716-3716 3750-3751 "
    "3792-3792 3900-3939 3990-3999",
    "Manufacturing": "2520-2589 2600-2699 2750-2769 3000-3099 3200-3569 3580-3629 3700-3709 "
    "3712-3713 3715-3715 3717-3749 3752-3791 3793-3799 3830-3839 3860-3899",
    "Energy": "1200-1399 2900-2999",
    "Chemicals": "2800-2829 2840-2899",
    "Technology": "3570-3579 3660-3692 3694-3699 3810-3829 7370-7379",
    "Telecommunications": "4800-4899",
    "Utilities": "4900-4949",
    "Shops": "5000-5999 7200-7299 7600-7699",
    "Healthcare": "2830-2839 3693-3693 3840-3859 8000-8099",
    FINANCE: "6000-6999",
}

_SPANS = sorted(
    (int(span.split("-")[0]), int(span.split("-")[1]), sector)
    for sector, spans in _RANGES.items()
    for span in spans.split()
)
_STARTS = [span[0] for span in _SPANS]


def sector_of(sic: int | None) -> str:
    """Return the sector of an industry code."""
    if sic is None:
        return OTHER
    place = bisect_right(_STARTS, sic) - 1
    if place < 0:
        return OTHER
    _, end, sector = _SPANS[place]
    return sector if sic <= end else OTHER


# Beyond the consumer sectors: sports shoes, phone and cable companies, airlines, cruises, hotels
# and leisure.
_CONSUMER_CODES = {
    3021,
    4512,
    4812,
    4813,
    4841,
    4481,
    7011,
    7812,
    7819,
    7822,
    7841,
    7948,
    7990,
    7997,
}
_WHOLESALE = range(5000, 5200)


def is_consumer(sic: int | None) -> bool:
    """Whether a company mostly sells to consumers, so that public attention may matter to it."""
    if sic is None or sic in _WHOLESALE:
        return False
    return sic in _CONSUMER_CODES or sector_of(sic) in (
        "Consumer non-durables",
        "Consumer durables",
        "Shops",
    )


def find_peers(
    companies: pd.DataFrame,
    cik: int,
    sic: int | None,
    size: float,
    by: str,
    count: int = 10,
    industry: Collection[str] = (),
) -> list[str]:
    """Return the companies most like one, closest first.

    If enough of the companies in `industry`, a finer list by someone else, are of a similar size,
    only those are used. Otherwise they come first, followed by those with the same four-digit
    industry code, those sharing three digits, and the rest of the sector. Within each they are
    ranked by how close their size is, and much smaller companies are left out. `by` says whether
    size means revenue or assets.
    """
    if not size > 0:
        return []
    ordinary = ~companies["ticker"].str.contains(_NOT_SHARES)
    # A company with fifty times its assets in revenue has made a typing error.
    plausible = ~(companies["revenue"] > 50 * companies["assets"])
    others = companies[
        (companies["cik"] != cik) & (companies[by] > size / 50) & plausible & ordinary
    ].copy()
    others["distance"] = np.abs(np.log(others[by] / size))
    others = others.sort_values("distance")
    listed = others.loc[others["ticker"].isin(list(industry)), "ticker"].tolist()
    if len(listed) >= _ENOUGH or sic is None:
        return listed[:count]
    sector = sector_of(sic)
    tiers = [others["sic"] == sic, others["sic"] // 10 == sic // 10]
    # "Other" has little in common, so there the first two digits have to do.
    tiers.append(
        others["sic"] // 100 == sic // 100
        if sector == OTHER
        else others["sic"].map(sector_of) == sector
    )
    chosen = [ticker for tier in tiers for ticker in others.loc[tier, "ticker"]]
    return list(dict.fromkeys([*listed, *chosen]))[:count]
