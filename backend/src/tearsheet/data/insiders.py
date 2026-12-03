"""Insider trades, from Form 4."""

from dataclasses import dataclass
from datetime import date
from xml.etree import ElementTree

from tearsheet.data.errors import ProviderError

# The only two codes for a decision to trade at the market price. The rest are grants, option
# exercises, gifts and shares withheld for tax.
BUY, SELL = "P", "S"


@dataclass(frozen=True)
class InsiderTrade:
    """One open-market trade in the company's shares. `shares` is negative for a sale."""

    day: date
    owner: str
    role: str
    shares: float
    price: float | None
    planned: bool
    """Whether it was arranged in advance under a 10b5-1 plan."""

    @property
    def value(self) -> float | None:
        """Dollars spent, or received if negative."""
        return None if self.price is None else self.shares * self.price


def raw_name(document: str) -> str:
    """Return the name of the data file behind a Form 4, which the SEC lists in a styled version."""
    return document.rpartition("/")[2]


def parse_form4(content: bytes, cik: int) -> list[InsiderTrade]:
    """Read the open-market trades in shares of the company with the given number.

    A company's list of filings also has those it made as an owner of other companies.
    """
    try:
        root = ElementTree.fromstring(content)
    except ElementTree.ParseError as error:
        raise ProviderError(f"A Form 4 can't be read ({error})") from error
    if _text(root, "issuer/issuerCik").lstrip("0") != str(cik):
        return []
    owners = root.findall("reportingOwner")
    name = _tidy(_text(owners[0], "reportingOwnerId/rptOwnerName")) if owners else ""
    planned = _text(root, "aff10b5One").lower() in ("1", "true")
    trades = []
    for row in root.iterfind("nonDerivativeTable/nonDerivativeTransaction"):
        code = _text(row, "transactionCoding/transactionCode")
        if code not in (BUY, SELL):
            continue
        shares = _number(row, "transactionAmounts/transactionShares/value")
        if not shares:
            continue
        trades.append(
            InsiderTrade(
                day=date.fromisoformat(_text(row, "transactionDate/value")[:10]),
                owner=name,
                role=_role(owners[0]) if owners else "",
                shares=shares if code == BUY else -shares,
                price=_number(row, "transactionAmounts/transactionPricePerShare/value"),
                planned=planned,
            )
        )
    return trades


def _role(owner: ElementTree.Element) -> str:
    def is_set(name: str) -> bool:
        return _text(owner, f"reportingOwnerRelationship/{name}").lower() in ("1", "true")

    title = _text(owner, "reportingOwnerRelationship/officerTitle")
    if is_set("isOfficer") and title and not title.lower().startswith("see remark"):
        return title
    for name, words in (
        ("isOfficer", "Officer"),
        ("isDirector", "Director"),
        ("isTenPercentOwner", "Owner of over 10%"),
    ):
        if is_set(name):
            return words
    return "Other"


def _tidy(name: str) -> str:
    """Turn "COOK TIMOTHY D" into "Cook Timothy D", leaving mixed case alone."""
    return name.title() if name.isupper() else name


def _text(element: ElementTree.Element, path: str) -> str:
    return (element.findtext(path) or "").strip()


def _number(element: ElementTree.Element, path: str) -> float | None:
    text = _text(element, path)
    return float(text) if text else None
