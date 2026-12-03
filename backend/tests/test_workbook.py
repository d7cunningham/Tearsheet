"""The Excel export. An independent program calculates every formula again."""

import io
from dataclasses import replace
from pathlib import Path
from typing import Any

import formulas
import openpyxl
import pytest

from tearsheet.desk import ResearchDesk
from tearsheet.research.workbook import build_workbook
from tests.test_desk import PEERS, desk, sources
from tests.test_street import fake_claude

__all__ = ["desk"]
pytestmark = pytest.mark.filterwarnings("ignore")

MODEL, TARGET, RATING = "Cash flow model", "Price target", "Rating"


class Calculated:
    """A workbook after every formula has been calculated."""

    def __init__(self, content: bytes, path: Path, changes: dict[tuple[str, str], Any]) -> None:
        self.sheets = openpyxl.load_workbook(io.BytesIO(content))
        for (sheet, label), value in changes.items():
            self.sheets[sheet].cell(self.row(sheet, label), 2).value = value
        self.sheets.save(path)
        self.file = path.name
        self.cells = formulas.ExcelModel().loads(str(path)).finish().calculate()

    def row(self, sheet: str, label: str) -> int:
        """Find the last row with this label, as a sheet's title can be the same."""
        return max(int(c.row) for c in self.sheets[sheet]["A"] if c.value == label)

    def at(self, sheet: str, address: str) -> Any:  # noqa: ANN401
        return self.cells[f"'[{self.file}]{sheet.upper()}'!{address}"].value[0, 0]

    def get(self, sheet: str, label: str, column: str = "B") -> Any:  # noqa: ANN401
        return self.at(sheet, f"{column}{self.row(sheet, label)}")


@pytest.fixture
def report(desk: ResearchDesk) -> dict[str, Any]:
    desk.refresh("AAA", replace(sources(), claude=fake_claude()[0]), peers=PEERS)
    base = desk.read("AAA")["valuation"]["assumptions"]
    desk.annotate("AAA", "=1+1", "", "", base | {"margin": 0.25, "wacc": 0.11})
    return desk.read("AAA")


def test_stored_results_are_what_the_formulas_give(report: dict[str, Any], tmp_path: Path) -> None:
    content = build_workbook(report)
    found = Calculated(content, tmp_path / "book.xlsx", {})
    stored = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
    count = 0
    for sheet in found.sheets:
        for cell in (c for row in sheet.iter_rows() for c in row if c.data_type == "f"):
            count += 1
            result, kept = (
                found.at(sheet.title, cell.coordinate), stored[sheet.title][cell.coordinate].value,
            )  # fmt: skip
            where = f"{sheet.title} {cell.coordinate}: {cell.value}"
            if isinstance(kept, str):
                assert result == kept, where
            else:
                assert float(result) == pytest.approx(kept, abs=1e-6), where
    assert count > 250
    assert found.row("Summary", "It is simple.") > found.row("Summary", "Upside")
    assert found.get(TARGET, "12-month price target") == pytest.approx(report["rating"]["target"])


def test_another_case_changes_the_target_and_the_score(
    report: dict[str, Any], desk: ResearchDesk, tmp_path: Path
) -> None:
    content = build_workbook(report)
    own = desk.value("AAA", report["notes"]["assumptions"])["result"]["per_share"]
    cases = {c["name"].capitalize(): c["per_share"] for c in report["valuation"]["scenarios"]}
    targets = []
    for case, value in [*cases.items(), ("My case", own)]:
        book = Calculated(content, tmp_path / "case.xlsx", {(MODEL, "Case"): case})
        assert book.get(MODEL, "Value per share") == pytest.approx(value)
        targets.append(book.get(TARGET, "12-month price target"))
    assert targets[0] < targets[1] < targets[2]

    # The treasury yield reaches the discount rate, the target and the score.
    dearer = Calculated(content, tmp_path / "rate.xlsx", {(MODEL, "10-year Treasury yield"): 0.06})
    assert dearer.get(MODEL, "Value per share") < cases["Base"]
    assert dearer.get(TARGET, "Return that investors require") > report["rating"]["cost_of_equity"]


def test_text_from_outside_is_never_a_formula(report: dict[str, Any]) -> None:
    report["comps"]["rows"][0]["name"] = '=HYPERLINK("http://bad","x")'
    book = openpyxl.load_workbook(io.BytesIO(build_workbook(report)))
    assert "=1+1" in [c.value for c in book["Notes"]["A"] if c.data_type == "s"]
    names = [c for c in book["Comparables"]["A"] if str(c.value).startswith("=HYPERLINK")]
    assert [c.data_type for c in names] == ["s"]


def test_companies_with_less_to_show(desk: ResearchDesk) -> None:
    desk.refresh("BANK", sources(), peers=["AAA", "BBB", "CCC"])
    bank = desk.read("BANK")
    sheets = openpyxl.load_workbook(io.BytesIO(build_workbook(bank))).sheetnames
    assert not {MODEL, TARGET} & set(sheets)  # Too few of these companies can be compared.

    # A report from before the rating, and one that nobody covers.
    old = bank | {"rating": None, "street": None, "sentiment": None}
    sheets = openpyxl.load_workbook(io.BytesIO(build_workbook(old))).sheetnames
    assert sheets[0] == "Summary"
    assert not {TARGET, RATING, "Street", "News"} & set(sheets)
