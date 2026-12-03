"""Reading filings: text, wording changes, revenue splits, insider trades and fund holdings."""

import io
import zipfile
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import httpx2
import pandas as pd
import pytest

from tearsheet.data.cache import Cache
from tearsheet.data.company import Filing, load_profile, update_profile
from tearsheet.data.errors import ProviderError
from tearsheet.data.filing_text import DISCUSSION, RISK_FACTORS, find_sections, read_paragraphs
from tearsheet.data.holdings import CUSIPS, load_ownership, parse_fails, summarise
from tearsheet.data.insiders import parse_form4, raw_name
from tearsheet.data.segments import parse_breakdowns, parse_labels, plain_name
from tearsheet.research.filings import report_pairs
from tearsheet.research.textdiff import compare_text
from tests.test_edgar import client

# Text


def test_visible_text_only() -> None:
    html = b"""<html><head><title>no</title></head><body>
      <ix:header><div>hidden <div>facts</div></div></ix:header>
      <div style="display: none">no</div><p>One <b>bold</b>&nbsp;word.</p>
      <table><tr><td><p>Sales</p></td><td>5</td></tr><tr><td>Costs</td><td>3</td></tr></table>
      <div>Caf\xc3\xa9<br>next</div></body></html>"""
    paragraphs = ["One bold word.", "Sales 5", "Costs 3", "Café", "next"]
    assert read_paragraphs(html) == paragraphs


def sentence(words: int, start: str = "Risk") -> str:
    return " ".join([start, *["word"] * (words - 1)]) + "."


def test_sections_are_found_despite_contents_page_headers_and_mentions() -> None:
    text = [
        "Item 1A. Risk Factors 9",
        "Item 1B. Unresolved Staff Comments 20",
        "Item 1A. Risk Factors",
        sentence(120),
        "Risk Factors",  # A page header in the middle of the section.
        "Properties we own could be damaged in ways that our insurance does not cover at all.",
        sentence(120),
        "Item 1B. Unresolved Staff Comments",
        sentence(500),
        # A full stop at the end, and a note after the title.
        "Item 7. Management\N{RIGHT SINGLE QUOTATION MARK}s Discussion and Analysis of Financial "
        "Condition and Results of Operations (amounts in millions, except per share data).",
        sentence(300),
        "Revenue 1,000 900 800",
        "Item 8. Financial Statements and Supplementary Data.",
        sentence(400),
    ]
    found = find_sections(text)
    # The header splits the section, and then the longer part counts.
    assert found[RISK_FACTORS].paragraphs == text[3:4] + text[5:7]
    assert found[DISCUSSION].paragraphs == [sentence(300)]


def test_short_sections_are_not_found() -> None:
    text = ["Item 1A. Risk Factors", "There have been no material changes to the risk factors."]
    assert find_sections(text) == {}


def test_the_exhibit_list_is_not_taken_for_a_section() -> None:
    title = "Management's Discussion and Analysis of Financial Condition - Segments"
    exhibits = [f"{sentence(20, 'Agreement')} Incorporated by reference to Exhibit 10."] * 12
    assert find_sections([title, *exhibits]) == {}


def test_a_paragraph_split_by_a_page_break_is_joined() -> None:
    first, second = sentence(100)[:-1], sentence(100, "continued")
    found = find_sections(["Item 1A. Risk Factors", first, "17", second, "Item 2. Properties"])
    assert found[RISK_FACTORS].paragraphs == [f"{first} {second}"]


# Wording changes


def test_wording_changes() -> None:
    before = [
        "We had 10 stores at the end of 2023.",
        "Our suppliers are mostly in Europe and could raise prices.",
        "This paragraph disappears entirely from the report.",
    ]
    after = [
        "We had 14 stores at the end of 2024.",
        "Our suppliers are mostly in Asia and could raise prices.",
        "Tariffs are something new to worry about now.",
    ]
    result = compare_text(before, after)
    # Only numbers changed in the first paragraph, so it isn't listed.
    assert {c.kind for c in result.changes} == {"added", "removed", "reworded"}
    assert (result.words_added, result.words_removed) == (8 + 1, 7 + 1)
    reworded = next(c for c in result.changes if c.kind == "reworded")
    assert [(p.kind, p.text) for p in reworded.pieces] == [
        ("same", "Our suppliers are mostly in"),
        ("removed", "Europe"),
        ("added", "Asia"),
        ("same", "and could raise prices."),
    ]
    assert 0 < result.similarity < 1


def test_identical_and_unrelated_text() -> None:
    same = compare_text(["One thing.", "One thing."], ["One thing.", "One thing."])
    assert same.similarity == pytest.approx(1)
    assert same.changes == []
    assert compare_text(["One thing."], ["Another matter"]).similarity == 0


def test_reports_are_paired_with_the_same_period_a_year_before() -> None:
    def report(form: str, period: str) -> Filing:
        day = date.fromisoformat(period)
        return Filing(1, period, form, day, day, "", "a.htm")

    filings = [
        report("10-Q", "2025-09-27"),
        report("10-Q", "2025-06-28"),
        report("10-K", "2024-12-28"),
        report("10-Q", "2024-09-28"),
    ]
    assert [(a.accession, b.accession) for a, b in report_pairs(filings)] == [
        ("2025-09-27", "2024-09-28")
    ]


# Revenue splits


def instance(*facts: tuple[str, str, float]) -> bytes:
    """Build an XBRL file from (axis, member, value) rows. Without an axis it is the total."""
    contexts = values = ""
    for n, (axis, member, value) in enumerate(facts):
        dimension = (
            f'<segment><d:explicitMember dimension="us-gaap:{axis}">x:{member}</d:explicitMember>'
            "</segment>"
            if axis
            else ""
        )
        contexts += (
            f'<context id="c{n}"><entity>{dimension}</entity><period>'
            "<startDate>2024-01-01</startDate><endDate>2024-12-31</endDate></period></context>"
        )
        values += f'<g:Revenues contextRef="c{n}">{value}</g:Revenues>'
    return (
        '<xbrl xmlns="http://www.xbrl.org/2003/instance" xmlns:d="http://xbrl.org/2006/xbrldi" '
        f'xmlns:g="http://fasb.org/us-gaap/2024">{contexts}{values}</xbrl>'
    ).encode()


def test_the_most_detailed_split_is_kept() -> None:
    axis = "ProductOrServiceAxis"
    parts = (("Goods", 70), ("Phones", 50), ("Laptops", 20), ("Services", 30))
    content = instance(("", "", 100), *((axis, name, value) for name, value in parts))
    (split,) = parse_breakdowns(content)
    assert (split.axis, split.total) == ("product", 100)
    assert split.parts == {"Phones": 50, "Laptops": 20, "Services": 30}


def test_a_split_that_does_not_add_up_is_ignored() -> None:
    axis = "StatementGeographicalAxis"
    assert parse_breakdowns(instance(("", "", 100), (axis, "US", 40), (axis, "CN", 10))) == []


def test_labels() -> None:
    linkbase = b"""<linkbase xmlns="http://www.xbrl.org/2003/linkbase"
        xmlns:x="http://www.w3.org/1999/xlink"><labelLink>
        <loc x:label="a" x:href="co.xsd#co_PhonesMember"/>
        <label x:label="b" x:role="http://www.xbrl.org/2003/role/label">Phones [Member]</label>
        <label x:label="b" x:role="http://www.xbrl.org/2003/role/terseLabel">Ph</label>
        <labelArc x:from="a" x:to="b"/></labelLink></linkbase>"""
    assert parse_labels(linkbase) == {"PhonesMember": "Phones"}
    assert plain_name("RestOfAsiaPacificSegmentMember") == "Rest Of Asia Pacific"


# Insider trades


def form4(*rows: tuple[str, str, str], issuer: str = "0000000001") -> bytes:
    trades = "".join(
        f"<nonDerivativeTransaction><transactionDate><value>2025-03-04</value></transactionDate>"
        f"<transactionCoding><transactionCode>{code}</transactionCode></transactionCoding>"
        f"<transactionAmounts><transactionShares><value>{shares}</value></transactionShares>"
        f"<transactionPricePerShare><value>{price}</value></transactionPricePerShare>"
        f"</transactionAmounts></nonDerivativeTransaction>"
        for code, shares, price in rows
    )
    return (
        f"<ownershipDocument><issuer><issuerCik>{issuer}</issuerCik></issuer><reportingOwner>"
        "<reportingOwnerId><rptOwnerName>DOE JANE</rptOwnerName></reportingOwnerId>"
        "<reportingOwnerRelationship><isOfficer>1</isOfficer><officerTitle>CFO</officerTitle>"
        "</reportingOwnerRelationship></reportingOwner><aff10b5One>1</aff10b5One>"
        f"<nonDerivativeTable>{trades}</nonDerivativeTable></ownershipDocument>"
    ).encode()


def test_only_open_market_trades_count() -> None:
    rows = (("P", "100", "10"), ("S", "40", "12.5"), ("A", "999", "0"), ("F", "50", "11"))
    bought, sold = parse_form4(form4(*rows), 1)
    assert (bought.owner, bought.role, bought.planned) == ("Doe Jane", "CFO", True)
    assert (bought.value, sold.value) == (1000, -500)
    assert raw_name("xslF345X05/form4.xml") == "form4.xml"


def test_trades_in_another_company_are_left_out() -> None:
    assert parse_form4(form4(("S", "40", "12.5"), issuer="0000000002"), 1) == []
    with pytest.raises(ProviderError, match="can't be read"):
        parse_form4(b"<html>", 1)


# Fund holdings


def test_amendments_replace_or_add_to_a_report(tmp_path: Path) -> None:
    reports = [  # accession, cik, filed, quarter, form, amendment
        ("a1", "1", "01-AUG-2025", "30-JUN-2025", "13F-HR", ""),
        ("a2", "1", "05-AUG-2025", "30-JUN-2025", "13F-HR/A", "RESTATEMENT"),
        ("a3", "1", "09-AUG-2025", "30-JUN-2025", "13F-HR/A", "NEW HOLDINGS"),
        ("b1", "2", "02-AUG-2025", "30-JUN-2025", "13F-HR", ""),
        ("b0", "2", "03-AUG-2025", "31-MAR-2025", "13F-HR", ""),  # A late one for last quarter.
        ("c1", "3", "02-AUG-2025", "30-JUN-2025", "13F-NT", ""),
    ]
    held = [  # accession, cusip, shares, type, put or call
        ("a1", "X", "100", "SH", ""),
        ("a2", "X", "70", "SH", ""),
        ("a2", "X", "5", "SH", ""),
        ("a3", "Y", "9", "SH", ""),
        ("b1", "x", "20", "SH", ""),
        ("b1", "X", "500", "SH", "Call"),
        ("b1", "X", "300", "PRN", ""),
        ("b0", "X", "1000", "SH", ""),
        ("c1", "X", "1000", "SH", ""),
    ]
    tables: dict[str, tuple[str, Sequence[tuple[str, ...]]]] = {
        "SUBMISSION": (
            "ACCESSION_NUMBER\tCIK\tFILING_DATE\tPERIODOFREPORT\tSUBMISSIONTYPE",
            [(a, cik, filed, quarter, form) for a, cik, filed, quarter, form, _ in reports],
        ),
        "COVERPAGE": (
            "ACCESSION_NUMBER\tFILINGMANAGER_NAME\tAMENDMENTTYPE",
            [(r[0], f'Fund "{r[1]}', r[5]) for r in reports],
        ),
        "INFOTABLE": ("ACCESSION_NUMBER\tCUSIP\tSSHPRNAMT\tSSHPRNAMTTYPE\tPUTCALL", held),
    }
    for name, (header, rows) in tables.items():
        lines = [header, *("\t".join(row) for row in rows)]
        (tmp_path / f"{name}.tsv").write_text("\n".join(lines))
    quarter, table = summarise(tmp_path)
    assert quarter == date(2025, 6, 30)
    assert list(table[["cusip", "cik", "shares"]].itertuples(index=False, name=None)) == [
        ("X", "1", 75),
        ("X", "2", 20),
        ("Y", "1", 9),
    ]


def test_ownership_follows_splits_and_new_security_codes(tmp_path: Path) -> None:
    cache = Cache(tmp_path)
    new, old = date(2025, 6, 30), date(2025, 3, 31)

    def store(name: str, *rows: tuple[str, str, str, float]) -> None:
        columns = ["cusip", "cik", "manager", "shares"]
        cache.write_frame(f"holdings/{name}", pd.DataFrame(rows, columns=columns))

    store(
        "q1",
        ("OLD", "1", "Fund", 10.0),
        ("OLD", "2", "Gone", 4.0),
        ("ZZZ", "3", "Late", 9.0),
        ("OLD", "4", "Silent", 8.0),
    )
    store(
        "q2",
        ("NEW", "1", "Fund Inc", 25.0),
        ("OLD", "3", "Late", 6.0),
        ("ZZZ", "2", "Gone", 1.0),
        ("NEW", "5", "Newcomer", 2.0),
    )
    index = pd.DataFrame({"file": ["q2", "q1"], "quarter": [new, old]})
    cache.write_frame("holdings/index", index)
    codes = [("AAA", "OLD"), ("AAA", "NEW"), ("BBB", "ZZZ")]
    cache.write_frame(CUSIPS, pd.DataFrame(codes, columns=["symbol", "cusip"]))

    splits = [(date(2025, 5, 1), 2.0), (date(2025, 7, 1), 3.0)]
    found = load_ownership(cache, "AAA", splits, date(2025, 9, 1))
    assert found is not None
    assert [(h.manager, h.shares, h.before) for h in found.holdings] == [
        ("Fund Inc", 75, 60),
        ("Late", 18, 0),
        ("Newcomer", 6, None),  # It filed nothing for the quarter before.
        ("Gone", 0, 24),  # And "Silent" has filed nothing since.
    ]
    assert load_ownership(cache, "CCC", [], date(2025, 9, 1)) is None
    assert load_ownership(cache, "AAA", [], date(2025, 7, 15)) is None  # Not reported yet.


def test_security_codes() -> None:
    text = "DATE|CUSIP|SYMBOL|QTY|NAME\n20250601|084670702|BRK.B|5|BERKSHIRE\nTrailer 1\n"
    assert parse_fails(text) == [("BRKB", "084670702")]


# The SEC's servers


def test_one_file_is_read_out_of_a_remote_archive() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("wanted.txt", "hello")
        archive.writestr("large.bin", b"\0" * 20_000_000)
    content, sent = buffer.getvalue(), 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal sent
        first, last = map(int, request.headers["Range"].removeprefix("bytes=").split("-"))
        sent += last - first + 1
        headers = {"Content-Range": f"bytes {first}-{last}/{len(content)}"}
        return httpx2.Response(206, content=content[first : last + 1], headers=headers)

    with client(handler).archive("https://www.sec.gov/a.zip") as remote:
        assert remote.read("wanted.txt") == b"hello"
    assert sent < len(content) / 2


def test_profile_reads_older_pages_until_there_are_enough_annual_reports(tmp_path: Path) -> None:
    def filings(*forms: str) -> dict[str, list[str]]:
        n = len(forms)
        return {
            "accessionNumber": [f"{form}-{i}" for i, form in enumerate(forms)],
            "form": list(forms),
            "filingDate": ["2025-02-01"] * n,
            "reportDate": ["2024-12-31", *[""] * (n - 1)],
            "items": [""] * n,
            "primaryDocument": ["a.htm"] * n,
        }

    pages = {
        "CIK0000000001.json": {
            "name": "Example",
            "sic": "3571",
            "sicDescription": "Computers",
            "exchanges": [None, "Nasdaq"],
            "filings": {
                "recent": filings("10-K", "424B2", "4"),
                "files": [{"name": "p1"}, {"name": "p2"}, {"name": "p3"}],
            },
        },
        "p1": filings("8-K"),
        "p2": filings("10-K", "10-K", "10-K"),
    }
    cache = Cache(tmp_path)
    cache.write_companies({"AAA": 1})
    edgar = client(lambda r: httpx2.Response(200, json=pages[r.url.path.rpartition("/")[2]]))
    update_profile(cache, edgar, 1)
    profile = load_profile(cache, "AAA")
    assert (profile.sic, profile.exchange) == (3571, "Nasdaq")
    assert [f.form for f in profile.filings] == ["10-K", "4", "8-K", "10-K", "10-K", "10-K"]
    assert profile.filings[0].period == date(2024, 12, 31)
    assert profile.of_form("10-K", before=date(2025, 2, 1)) == []
