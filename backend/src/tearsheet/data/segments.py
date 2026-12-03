"""Revenue by segment, product and region, from the XBRL attached to annual reports.

The SEC's company-wide data leaves these breakdowns out, so they are read from each filing.
"""

import io
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from itertools import combinations
from xml.etree import ElementTree

from tearsheet.data.concepts import CONCEPTS

AXES = {
    "StatementBusinessSegmentsAxis": "segment",
    "ProductOrServiceAxis": "product",
    "StatementGeographicalAxis": "region",
}

_INSTANCE = "{http://www.xbrl.org/2003/instance}"
_DIMENSIONS = "{http://xbrl.org/2006/xbrldi}"
_LINK = "{http://www.xbrl.org/2003/linkbase}"
_XLINK = "{http://www.w3.org/1999/xlink}"

# Says that a figure is for the operating segments, which is what is wanted anyway.
_IGNORED = {("ConsolidationItemsAxis", "OperatingSegmentsMember")}
_YEAR = range(350, 381)
_TOLERANCE = 0.01
_MOST_MEMBERS = 18


@dataclass(frozen=True)
class Breakdown:
    """How one year's revenue splits along one axis. `parts` is keyed by XBRL member."""

    axis: str
    year_end: date
    total: float
    parts: dict[str, float]


def parse_breakdowns(instance: bytes) -> list[Breakdown]:
    """Read every full-year revenue split that adds up to total revenue.

    Companies report some parts twice, as a group and as its members: Apple has "Products" next to
    "iPhone" and "Mac". The most detailed set that adds up to the total is kept.
    """
    root = ElementTree.parse(io.BytesIO(instance)).getroot()
    contexts = {c.get("id"): _context(c) for c in root.iter(f"{_INSTANCE}context")}
    totals: dict[tuple[str, date], float] = {}
    parts: dict[tuple[str, str, date], dict[str, float]] = {}
    tags = CONCEPTS["revenue"].tags
    for element in root:
        tag = element.tag.rpartition("}")[2]
        context = contexts.get(element.get("contextRef"))
        if tag not in tags or context is None or not element.text:
            continue
        (start, end), dimensions = context
        if (end - start).days + 1 not in _YEAR:
            continue
        value = float(element.text)
        if not dimensions:
            totals[tag, end] = value
        elif len(dimensions) == 1:
            axis, member = dimensions[0]
            if axis in AXES:
                parts.setdefault((AXES[axis], tag, end), {})[member] = value

    found: dict[tuple[str, date], Breakdown] = {}
    for (axis, tag, end), members in sorted(parts.items(), key=lambda item: tags.index(item[0][1])):
        total = totals.get((tag, end)) or max(
            (value for (_, day), value in totals.items() if day == end), default=0.0
        )
        chosen = _add_up(members, total)
        known = found.get((axis, end))
        if chosen and (known is None or len(chosen) > len(known.parts)):
            found[axis, end] = Breakdown(axis, end, total, chosen)
    return list(found.values())


def _context(
    element: ElementTree.Element,
) -> tuple[tuple[date, date], list[tuple[str, str]]] | None:
    period = element.find(f"{_INSTANCE}period")
    dates = [] if period is None else [(part.text or "").strip()[:10] for part in period]
    if len(dates) != 2:
        return None
    dimensions = [
        (_local(member.get("dimension")), _local(member.text))
        for member in element.iter(f"{_DIMENSIONS}explicitMember")
    ]
    kept = [pair for pair in dimensions if pair not in _IGNORED]
    return (date.fromisoformat(dates[0]), date.fromisoformat(dates[1])), kept


def _local(name: str | None) -> str:
    return (name or "").strip().rpartition(":")[2]


def _add_up(members: Mapping[str, float], total: float) -> dict[str, float]:
    """Return the largest set of at least two members that adds up to the total."""
    items = [(name, value) for name, value in members.items() if value]
    if total <= 0 or len(items) > _MOST_MEMBERS:
        return {}
    for size in range(len(items), 1, -1):
        for chosen in combinations(items, size):
            if abs(sum(value for _, value in chosen) - total) <= _TOLERANCE * total:
                return dict(chosen)
    return {}


def parse_labels(linkbase: bytes) -> dict[str, str]:
    """Return the names a company gives to its XBRL elements."""
    root = ElementTree.parse(io.BytesIO(linkbase)).getroot()
    targets = {
        locator.get(f"{_XLINK}label"): (locator.get(f"{_XLINK}href") or "").rpartition("#")[2]
        for locator in root.iter(f"{_LINK}loc")
    }
    texts = {
        label.get(f"{_XLINK}label"): label.text
        for label in root.iter(f"{_LINK}label")
        if (label.get(f"{_XLINK}role") or "").endswith("/role/label")
    }
    names = {}
    for arc in root.iter(f"{_LINK}labelArc"):
        element = targets.get(arc.get(f"{_XLINK}from"))
        text = texts.get(arc.get(f"{_XLINK}to"))
        if element and text:
            names[element.partition("_")[2]] = re.sub(r"\s*\[Member\]$", "", text).strip()
    return names


def plain_name(member: str) -> str:
    """Turn a member such as `RestOfAsiaPacificSegmentMember` into words, without a label."""
    text = re.sub(r"(Segment)?Member$", "", member) or member
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", text)
