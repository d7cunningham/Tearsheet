"""The readable text of 10-K and 10-Q filings, and the sections worth comparing."""

import re
from dataclasses import dataclass
from html.parser import HTMLParser

RISK_FACTORS = "risk_factors"
DISCUSSION = "discussion"

_BLOCKS = {"p", "div", "tr", "li", "br", "table", "h1", "h2", "h3", "h4", "h5", "h6", "hr"}
_EMPTY = {"br", "hr", "img", "input", "meta", "link", "col"}
_HIDDEN = {"ix:header", "script", "style", "head"}
_LEAST_WORDS = 150
_LEAST_EXHIBITS = 10

# Section titles that mark where one part of a report ends and the next begins.
_TITLES = {
    RISK_FACTORS: r"risk factors",
    DISCUSSION: r"management.{0,3}s discussion and analysis",
    "staff": r"unresolved staff comments",
    "security": r"cybersecurity",
    "properties": r"properties",
    "legal": r"legal proceedings",
    "mine": r"mine safety disclosures",
    "market": r"quantitative and qualitative disclosures? about market risk",
    "statements": r"(notes to )?(the )?(consolidated )?financial statements"
    r"( and supplementary data)?|reports? of independent registered public accounting firm",
    "controls": r"controls and procedures",
    "sales": r"unregistered sales of equity securities",
    "equity": r"market for (the )?registrant",
    "other": r"other information",
    "exhibits": r"exhibits",
}
_HEADING = re.compile(
    r"(part\s+i+\W+)?(item\s*\d+[abc]?\W*)?("
    + "|".join(f"(?P<{name}>{title})" for name, title in _TITLES.items())
    + r")(?P<rest>.*)",
    re.IGNORECASE,
)
_LONGEST_NUMBERED = 45
_LONGEST_REST = 14


class _TextParser(HTMLParser):
    """Collects paragraphs. Table rows become one paragraph each."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.paragraphs: list[str] = []
        self._parts: list[str] = []
        self._hidden: list[str] = []
        self._rows = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._hidden:
            if tag == self._hidden[0]:
                self._hidden.append(tag)
            return
        style = (dict(attrs).get("style") or "").replace(" ", "").lower()
        if (tag in _HIDDEN or "display:none" in style) and tag not in _EMPTY:
            self._hidden.append(tag)
            return
        if tag == "tr":
            self.flush()
            self._rows += 1
        elif tag in ("td", "th"):
            self._parts.append(" ")
        elif tag in _BLOCKS and not self._rows:
            self.flush()
        elif tag in _BLOCKS:
            self._parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if self._hidden:
            if tag == self._hidden[0]:
                self._hidden.pop()
            return
        if tag == "tr":
            self._rows = max(0, self._rows - 1)
            self.flush()
        elif tag in _BLOCKS and not self._rows:
            self.flush()

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self._parts.append(data)

    def flush(self) -> None:
        text = re.sub(r"\s+", " ", "".join(self._parts)).strip()
        self._parts = []
        if text:
            self.paragraphs.append(text)


@dataclass(frozen=True)
class Section:
    """One section of a report, as paragraphs of prose."""

    name: str
    paragraphs: list[str]

    @property
    def words(self) -> int:
        """Its length."""
        return sum(len(paragraph.split()) for paragraph in self.paragraphs)


def read_paragraphs(html: bytes) -> list[str]:
    """Return the visible text of a filing."""
    parser = _TextParser()
    parser.feed(html.decode("utf-8", errors="replace"))
    parser.close()
    parser.flush()
    return parser.paragraphs


def find_sections(paragraphs: list[str]) -> dict[str, Section]:
    """Find the risk factors and the management discussion.

    Titles also appear in the table of contents and in page headers, so the longest stretch of
    text that follows one is taken. A few companies use their own layout, and then nothing is found.
    """
    headings = [
        (i, name) for i, text in enumerate(paragraphs) if (name := _heading(text)) is not None
    ]
    best: dict[str, Section] = {}
    for place, (start, name) in enumerate(headings):
        if name not in (RISK_FACTORS, DISCUSSION):
            continue
        end = next((i for i, other in headings[place + 1 :] if other != name), len(paragraphs))
        section = Section(name, _prose(paragraphs[start + 1 : end]))
        if section.words < _LEAST_WORDS or _is_exhibit_list(section):
            continue
        if name not in best or section.words > best[name].words:
            best[name] = section
    return best


def _is_exhibit_list(section: Section) -> bool:
    """Whether this is the list of exhibits, which can follow a mention of a section's title."""
    references = sum("by reference" in text.lower() for text in section.paragraphs)
    return references >= _LEAST_EXHIBITS and references > len(section.paragraphs) / 2


def _heading(text: str) -> str | None:
    if len(text.split()) > _LONGEST_NUMBERED:
        return None
    match = _HEADING.match(text)
    if match is None:
        return None
    name = next(name for name in _TITLES if match[name])
    if match[2]:  # "Item 7." is only ever followed by a title.
        return name
    rest = match["rest"].strip()
    words = len(rest.split())
    if words > _LONGEST_REST or (rest.endswith(".") and words > 4):
        return None
    # "Properties we own" is a sentence.
    return name if name == DISCUSSION or words <= 2 else None


def _prose(paragraphs: list[str]) -> list[str]:
    """Keep the prose, and join paragraphs that a page break split."""
    kept: list[str] = []
    for paragraph in filter(_is_prose, paragraphs):
        if kept and paragraph[0].islower() and kept[-1][-1] not in ".:;?!":
            kept[-1] += f" {paragraph}"
        else:
            kept.append(paragraph)
    return kept


def _is_prose(text: str) -> bool:
    """Leave out table rows, page numbers and headings."""
    letters = sum(c.isalpha() for c in text)
    return len(text.split()) >= 8 and letters > 0.6 * len(text)
