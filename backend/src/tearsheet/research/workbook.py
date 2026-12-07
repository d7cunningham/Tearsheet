"""The company report as an Excel workbook.

It is a working model and not a copy of the page. The cash flow model, the price target and the
rating are formulas that follow from each other, so changing an assumption changes all three.

Colours follow the custom in banks: blue for inputs, black for formulas and green for links to other
sheets. Every formula is stored with its result, so programs that don't calculate show it too.
"""

import io
import math
from collections.abc import Sequence
from datetime import date, datetime
from typing import Any

import xlsxwriter
from xlsxwriter.utility import xl_col_to_name
from xlsxwriter.workbook import Format, Workbook
from xlsxwriter.worksheet import Worksheet

from tearsheet.research import dcf
from tearsheet.research.rating import HIGH, LOW, POINTS_PER_RETURN, VALUATION, decide
from tearsheet.research.target import CASH_FLOW_NAME, CLOSING, NEWS_EFFECT, NEWS_NAME

_MILLION = 1e6
_INK, _ACCENT, _PALE, _LINE = "#111111", "#009A04", "#E9F7E9", "#BFBFBF"
_BLUE, _GREEN = "#0000FF", "#008000"

_MONEY = "$#,##0.00;($#,##0.00);-"
_WHOLE = "#,##0;(#,##0);-"
_PERCENT = "0.0%;(0.0%);0.0%"
_TIMES = "0.0x"
_NUMBER = "0.00"
_DAY = "d mmm yyyy"

TARGET, MODEL, COMPS, FINANCIALS = "Price target", "Cash flow model", "Comparables", "Financials"
STREET, NEWS, RATING = "Street", "News", "Rating"

Value = float | str | None


class _Sheet:
    """Writes to one worksheet. Rows and columns count from zero, and `at` gives their address."""

    def __init__(self, book: Workbook, formats: dict[Any, Format], name: str, title: str) -> None:
        self.book, self.formats, self.name = book, formats, name
        self.sheet: Worksheet = book.add_worksheet(name)
        self.sheet.hide_gridlines(2)
        self.sheet.set_landscape()
        self.sheet.fit_to_pages(1, 0)
        self.sheet.set_column(0, 0, 40, self.style())
        self.sheet.set_column(1, 30, 13, self.style())
        self.sheet.set_row(0, 24)
        self.text(0, 0, title, bold=True, font_size=16)
        self.row = 2

    def style(self, **options: Any) -> Format:  # noqa: ANN401
        """Return a cell format, making each only once."""
        key = tuple(sorted(options.items()))
        if key not in self.formats:
            base = {"font_name": "Arial", "font_size": 10, "valign": "vcenter"}
            self.formats[key] = self.book.add_format(base | options)
        return self.formats[key]

    def text(self, row: int, col: int, text: str, **options: Any) -> None:  # noqa: ANN401
        """Write text as it is. Headlines and filings could start with an equals sign."""
        self.sheet.write_string(row, col, text, self.style(**options))

    def input(self, row: int, col: int, value: Value, form: str = _WHOLE, **options: Any) -> None:  # noqa: ANN401
        """Write a figure that comes from outside the workbook."""
        if value is None:
            self.text(row, col, "n/a", align="right", font_color="#808080")
        elif isinstance(value, str):
            self.text(row, col, value, **options)
        else:
            style = self.style(num_format=form, font_color=_BLUE, **options)
            self.sheet.write_number(row, col, value, style)

    def formula(
        self,
        row: int,
        col: int,
        formula: str,
        value: Value,
        form: str = _WHOLE,
        **options: Any,  # noqa: ANN401
    ) -> None:
        """Write a formula together with its result."""
        colour = _GREEN if "!" in formula else "#000000"
        style = self.style(**({"num_format": form, "font_color": colour} | options))
        self.sheet.write_formula(row, col, f"={formula}", style, "" if value is None else value)

    def day(self, row: int, col: int, day: str, align: str = "right") -> None:
        """Write a date from its ISO form."""
        when = datetime.fromisoformat(day).replace(tzinfo=None)
        self.sheet.write_datetime(row, col, when, self.style(num_format=_DAY, align=align))

    def link(self, row: int, col: int, url: str, text: str) -> None:
        """Write a link, if it leads to a website."""
        if url.startswith(("https://", "http://")) and len(url) < 2000:
            style = self.style(font_color=_BLUE, underline=1)
            self.sheet.write_url(row, col, url, style, text[:250])
        else:
            self.text(row, col, text)

    def heading(self, title: str, *columns: str) -> None:
        """Start a table, with its name over the first column."""
        band = {"bold": True, "font_color": "#FFFFFF", "bg_color": _INK}
        self.text(self.row, 0, title, **band, bottom=2, bottom_color=_ACCENT)
        for col, name in enumerate(columns, 1):
            self.text(
                self.row, col, name, **band, bottom=2, bottom_color=_ACCENT,
                align="right", text_wrap=True,
            )  # fmt: skip
        self.row += 1

    def note(self, text: str) -> None:
        """Write a remark in grey."""
        self.text(self.row, 0, text, italic=True, font_color="#666666")
        self.row += 1

    def at(self, row: int, col: int) -> str:
        """Return the address of a cell for use on this sheet."""
        return f"${xl_col_to_name(col)}${row + 1}"

    def ref(self, row: int, col: int) -> str:
        """Return the address of a cell for use on other sheets."""
        return f"'{self.name}'!{self.at(row, col)}"


def build_workbook(report: dict[str, Any]) -> bytes:
    """Return a report, as `ResearchDesk.read` gives it, as the bytes of an .xlsx file."""
    buffer = io.BytesIO()
    options = {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False}
    with xlsxwriter.Workbook(buffer, options) as book:
        book.set_properties({"title": f"{report['name']} ({report['ticker']})"})
        _Writer(book, report).write()
    return buffer.getvalue()


class _Writer:
    """Writes the sheets in an order where each can refer to those before it."""

    def __init__(self, book: Workbook, report: dict[str, Any]) -> None:
        self.book, self.report = book, report
        self.formats: dict[Any, Format] = {}
        rating = report["rating"]
        self.rating = rating if rating and rating["reason"] is None else None
        valuation = report["valuation"]
        self.model = valuation if valuation["reason"] is None else None
        self.price: float = report["snapshot"]["price"]
        # Addresses that other sheets refer to.
        self.refs: dict[str, str] = {}

    def add(self, name: str, title: str) -> _Sheet:
        return _Sheet(self.book, self.formats, name, title)

    def write(self) -> None:
        name = f"{self.report['name']} ({self.report['ticker']})"
        summary = self.add("Summary", name)
        # The order of the tabs is the order in which they are added.
        target = self.add(TARGET, "Price target") if self.rating else None
        model = self.add(MODEL, "Cash flow model") if self.model else None
        comps = self.add(COMPS, "Comparable companies")
        financials = self.add(FINANCIALS, "Financials, $ millions")
        rating = self.add(RATING, "Rating") if self.rating else None
        self._financials(financials)
        if model:
            self._model(model)
        self._comps(comps)
        self._segments()
        self._street()
        self._news()
        if target and rating:
            self._target(target)
            self._rating(rating)
        self._filings()
        self._notes()
        self._summary(summary)
        summary.sheet.activate()

    # Summary

    def _summary(self, s: _Sheet) -> None:
        report, snapshot = self.report, self.report["snapshot"]
        place = (snapshot["sector"], snapshot["industry"], snapshot["exchange"])
        s.text(1, 0, ", ".join(part for part in place if part), font_color="#666666")
        s.row = 3
        s.heading("Rating and target", "")
        rating = self.rating
        if rating:
            for label, key, value, form in (
                ("Rating", "rating", rating["rating"], "@"),
                ("12-month price target", "target", rating["target"], _MONEY),
                ("Upside", "upside", rating["upside"], _PERCENT),
                ("Expected return with dividends", "expected", rating["expected_return"], _PERCENT),
                ("Rating score, out of 100", "score", rating["score"], "0.0"),
            ):
                s.text(s.row, 0, label)
                s.formula(
                    s.row, 1, self.refs[key], value, form,
                    bold=True, align="right", bg_color=_PALE,
                )  # fmt: skip
                s.row += 1
        else:
            s.note((report["rating"] or {}).get("reason") or "This report has no rating.")
        street = report["street"]
        if street and street["target"]:
            s.text(s.row, 0, "Wall Street's average target")
            s.formula(s.row, 1, self.refs["street_target"], street["target"], _MONEY, align="right")
            s.row += 1
        s.row += 1

        s.heading("Market data", "")
        multiples = snapshot["multiples"]
        rows: list[tuple[str, Value, str]] = [
            ("Share price", self.price, _MONEY),
            ("12-month low", snapshot["low"], _MONEY),
            ("12-month high", snapshot["high"], _MONEY),
            ("Return over 12 months, with dividends", snapshot["return_year"], _PERCENT),
            ("SPY over the same time", snapshot["market_return_year"], _PERCENT),
            ("Dividend yield", snapshot["dividend_yield"], _PERCENT),
            ("Shares, millions", snapshot["shares"] / _MILLION, _WHOLE),
            ("Market value, $ millions", multiples["market_cap"] / _MILLION, _WHOLE),
            ("Enterprise value, $ millions", multiples["enterprise_value"] / _MILLION, _WHOLE),
            ("P/E", multiples["pe"], _TIMES),
            ("EV/EBITDA", multiples["ev_ebitda"], _TIMES),
            ("P/S", multiples["ps"], _TIMES),
            ("Free cash flow yield", multiples["fcf_yield"], _PERCENT),
        ]
        for label, value, form in rows:
            s.text(s.row, 0, label)
            s.input(s.row, 1, value, form)
            s.row += 1
        s.text(s.row, 0, "Price date")
        s.day(s.row, 1, snapshot["price_date"])
        s.row += 2

        if rating:
            written = report["explanation"]
            if written and written["reason"] is None:
                for title, part in (("rating", "rating"), ("price target", "valuation")):
                    if written[part]:
                        s.heading(f"Reasons for the {title}, written by AI")
                        for sentence in written[part]:
                            s.text(s.row, 0, sentence)
                            s.row += 1
                        s.row += 1
            for title, points in (
                ("Strengths", rating["strengths"]), ("Weaknesses", rating["weaknesses"]),
            ):  # fmt: skip
                s.heading(title)
                for point in points or ["None stand out."]:
                    s.text(s.row, 0, point)
                    s.row += 1
                s.row += 1
        if report["warnings"]:
            s.heading("Warnings")
            for warning in report["warnings"]:
                s.text(s.row, 0, warning)
                s.row += 1
            s.row += 1
        s.heading("Colours")
        s.text(s.row, 0, "Input or reported figure", font_color=_BLUE)
        s.text(s.row + 1, 0, "Formula")
        s.text(s.row + 2, 0, "Link to another sheet", font_color=_GREEN)
        s.text(s.row + 3, 0, "Meant to be changed", font_color=_BLUE, bg_color=_PALE)
        s.row += 5
        s.note(f"Made by Tearsheet on {report['created'][:10]} from SEC filings and Yahoo Finance.")
        s.note("Not investment advice. On past data, the rating didn't predict returns.")
        self._price_chart(s)

    def _price_chart(self, s: _Sheet) -> None:
        prices = self.report["prices"]
        # One point a week is plenty for a chart.
        days = list(range(0, len(prices["dates"]), 5))
        if len(days) < 2:
            return
        data = self.add("Price data", "Total return, start = 100")
        data.heading("Day", self.report["ticker"], "SPY")
        first = data.row
        for day in days:
            data.day(data.row, 0, prices["dates"][day], "left")
            data.input(data.row, 1, prices["company"][day], _NUMBER)
            data.input(data.row, 2, prices["market"][day], _NUMBER)
            data.row += 1
        chart = self.book.add_chart({"type": "line"})
        for col, colour in ((1, _ACCENT), (2, "#808080")):
            chart.add_series({
                "name": [data.name, first - 1, col],
                "categories": [data.name, first, 0, data.row - 1, 0],
                "values": [data.name, first, col, data.row - 1, col],
                "line": {"color": colour, "width": 2},
            })  # fmt: skip
        self._finish(chart, "Total return, start = 100")
        # As text, because some programs stretch an axis of dates far into the future.
        chart.set_x_axis({
            "text_axis": True, "num_format": "mmm yyyy", "interval_unit": len(days) // 5,
            "label_position": "low",
        })  # fmt: skip
        values = [prices[name][day] for name in ("company", "market") for day in days]
        chart.set_y_axis({
            "min": 50 * math.floor(min(values) / 50), "max": 50 * math.ceil(max(values) / 50),
            "num_format": "0", "major_gridlines": {"visible": True, "line": {"color": "#E5E5E5"}},
        })  # fmt: skip
        s.sheet.insert_chart(3, 3, chart)

    def _finish(self, chart: Any, title: str, width: int = 680, height: int = 340) -> None:  # noqa: ANN401
        font = {"name": "Arial", "size": 12, "bold": True}
        chart.set_title({"name": title, "name_font": font, "overlay": False})
        chart.set_legend({"position": "bottom"})
        chart.set_y_axis({"major_gridlines": {"visible": True, "line": {"color": "#E5E5E5"}}})
        chart.set_size({"width": width, "height": height})

    # Financials

    def _financials(self, s: _Sheet) -> None:
        business = self.report["business"]
        periods = [*business["years"], business["latest"]]
        names = [f"FY{year['end'][:4]}" for year in business["years"]]
        s.heading("Income statement", *names, "Last 12 months")
        s.sheet.freeze_panes(s.row, 1)
        rows: dict[str, int] = {}

        def reported(name: str, label: str, bold: bool = False) -> None:
            rows[name] = s.row
            s.text(s.row, 0, label, bold=bold)
            for col, period in enumerate(periods, 1):
                value = period[name]
                s.input(s.row, col, None if value is None else value / _MILLION, bold=bold)
            s.row += 1

        def derived(label: str, top: str, bottom: str, value: str | None = None) -> None:
            """Write one row over another, where both are known and the second is positive."""
            s.text(s.row, 0, label, italic=True, indent=1)
            for col, period in enumerate(periods, 1):
                above, below = period[top], period[bottom]
                if above is None or not below or below <= 0:
                    s.input(s.row, col, None)
                    continue
                formula = f"{s.at(rows[top], col)}/{s.at(rows[bottom], col)}"
                s.formula(s.row, col, formula, above / below, _PERCENT, italic=True)
            s.row += 1

        def combined(name: str, label: str, first: str, sign: str, second: str) -> None:
            rows[name] = s.row
            s.text(s.row, 0, label, bold=True)
            for col, period in enumerate(periods, 1):
                a, b = period[first], period[second]
                if a is None or b is None:
                    s.input(s.row, col, None)
                    continue
                formula = f"{s.at(rows[first], col)}{sign}{s.at(rows[second], col)}"
                result = (a + b if sign == "+" else a - b) / _MILLION
                s.formula(s.row, col, formula, result, bold=True)
            s.row += 1

        reported("revenue", "Revenue", bold=True)
        s.text(s.row, 0, "Growth", italic=True, indent=1)
        for col in range(2, len(names) + 1):
            before, now = periods[col - 2]["revenue"], periods[col - 1]["revenue"]
            if now is not None and before and before > 0:
                formula = f"{s.at(rows['revenue'], col)}/{s.at(rows['revenue'], col - 1)}-1"
                s.formula(s.row, col, formula, now / before - 1, _PERCENT, italic=True)
        s.row += 1
        reported("gross_profit", "Gross profit")
        derived("Gross margin", "gross_profit", "revenue")
        reported("research", "Research and development")
        reported("operating_income", "Operating income", bold=True)
        derived("Operating margin", "operating_income", "revenue")
        reported("depreciation", "Depreciation and amortisation")
        combined("ebitda", "EBITDA", "operating_income", "+", "depreciation")
        reported("interest_expense", "Interest expense")
        reported("pretax_income", "Income before tax")
        reported("income_tax", "Income tax")
        derived("Tax rate", "income_tax", "pretax_income")
        reported("net_income", "Net income", bold=True)
        derived("Net margin", "net_income", "revenue")
        s.row += 1
        s.heading("Cash flow", *names, "Last 12 months")
        reported("operating_cash_flow", "Operating cash flow")
        reported("capex", "Capital expenditure")
        combined("free_cash_flow", "Free cash flow", "operating_cash_flow", "-", "capex")
        derived("Capital expenditure to revenue", "capex", "revenue")
        reported("stock_compensation", "Share-based pay")
        reported("dividends", "Dividends")
        reported("buybacks", "Share buybacks")
        reported("acquisitions", "Acquisitions")
        s.row += 1
        s.heading("Balance sheet", *names, "Latest")
        reported("receivables", "Receivables")
        reported("inventory", "Inventory")
        reported("fixed_assets", "Property and equipment")
        reported("total_assets", "Total assets")
        reported("equity", "Equity")
        derived("Return on equity", "net_income", "equity")
        s.row += 1
        s.note("Source: SEC filings (XBRL). n/a means that the company didn't report it as such.")
        last = len(periods)
        for name in ("revenue", "operating_income", "ebitda", "net_income", "equity"):
            self.refs[f"latest_{name}"] = s.ref(rows[name], last)

        chart = self.book.add_chart({"type": "column"})
        for name, colour in (("revenue", _INK), ("net_income", _ACCENT)):
            chart.add_series({
                "name": [s.name, rows[name], 0],
                "categories": [s.name, 2, 1, 2, len(names)],
                "values": [s.name, rows[name], 1, rows[name], len(names)],
                "fill": {"color": colour},
            })  # fmt: skip
        self._finish(chart, "Revenue and net income, $ millions")
        s.sheet.insert_chart(s.row + 1, 0, chart)

    # The cash flow model

    def _model(self, s: _Sheet) -> None:
        assert self.model is not None
        model, capital = self.model, self.model["capital"]
        start = dcf.Start(**model["start"])
        saved = self.report["notes"]["assumptions"]
        cases = {c["name"].capitalize(): c["assumptions"] for c in model["scenarios"]}
        if saved:
            cases["My case"] = saved
        chosen = dcf.Assumptions(**cases["Base"])
        result = dcf.value(start, chosen)
        s.sheet.set_column(0, 0, 44, s.style())

        s.text(s.row, 0, "Case", bold=True)
        s.text(s.row, 1, "Base", bold=True, font_color=_BLUE, bg_color="#FFFF00", align="right")
        s.sheet.data_validation(s.row, 1, s.row, 1, {"validate": "list", "source": list(cases)})
        s.text(s.row, 2, "Choose one from the list. Everything follows, even the rating.",
               italic=True, font_color="#666666")  # fmt: skip
        case = s.at(s.row, 1)
        s.row += 2

        # How the discount rate is built.
        s.heading("Discount rate", "")
        first = s.row
        inputs = (
            ("10-year Treasury yield", capital["risk_free"], _PERCENT),
            ("Beta over five years, moved a third towards one", capital["beta"], _NUMBER),
            ("Equity risk premium", capital["equity_premium"], _PERCENT),
        )
        for label, value, form in inputs:
            s.text(s.row, 0, label)
            s.input(s.row, 1, value, form)
            s.row += 1
        s.text(s.row, 0, "Cost of equity", bold=True)
        risk_free, beta, premium, equity = (s.at(first + n, 1) for n in range(4))
        s.formula(
            s.row, 1, f"{risk_free}+{beta}*{premium}", capital["cost_of_equity"], _PERCENT,
            bold=True,
        )  # fmt: skip
        self.refs["cost_of_equity"] = s.ref(s.row, 1)
        s.row += 1
        for label, value in (
            ("Cost of debt before tax", capital["cost_of_debt"]),
            ("Equity share of funding", capital["equity_weight"]),
        ):
            s.text(s.row, 0, label)
            s.input(s.row, 1, value, _PERCENT)
            s.row += 1
        debt, share = s.at(s.row - 2, 1), s.at(s.row - 1, 1)
        s.text(s.row, 0, "Weighted average (WACC)", bold=True)
        wacc_row = s.row
        s.row += 2

        # The assumptions of each case.
        columns = [*cases, "In use"]
        s.heading("Assumptions", *columns)
        header = s.row - 1
        used = len(columns)
        names = s.at(header, 1) + ":" + s.at(header, used - 1)
        sources = model["sources"]
        fields = (
            ("first_growth", "Revenue growth, year 1", _PERCENT,
             "Analysts' forecasts" if sources["growth"] else "Recent years"),
            ("second_growth", "Revenue growth, year 2", _PERCENT,
             "Analysts' forecasts" if sources["growth"] else "Recent years"),
            ("growth", "Revenue growth, years 3 to 5", _PERCENT,
             "Then falls evenly to long-run growth"),
            ("terminal_growth", "Long-run growth", _PERCENT, "After year 10"),
            ("margin", "Operating margin, year 5", _PERCENT, "Before one-off charges"),
            ("tax_rate", "Tax rate", _PERCENT, "Middle of five years"),
            ("wacc", "Discount rate", _PERCENT, "From the calculation above"),
            ("capex", "Capital expenditure to revenue", _PERCENT, "Average of three years"),
            ("depreciation", "Depreciation to revenue", _PERCENT, "Average of three years"),
            ("working_capital", "Working capital per $ of growth", _PERCENT, "Balance sheet"),
            ("exit_multiple", "Exit multiple, EV/EBITDA", _TIMES,
             "Median of similar companies, from 6x to 16x" if sources["multiple"] else "Assumed"),
        )  # fmt: skip
        a: dict[str, str] = {}
        lines = {name: s.row + n for n, (name, *_) in enumerate(fields)}
        tax = s.at(lines["tax_rate"], 2)
        s.formula(
            wacc_row, 1, f"{share}*{equity}+(1-{share})*{debt}*(1-{tax})", capital["wacc"],
            _PERCENT, bold=True,
        )  # fmt: skip
        s.text(
            wacc_row, 2, "The cases use it within 6% and 20%.", italic=True, font_color="#666666"
        )
        low, high = dcf.WACC_LIMITS
        base = f"ROUND(MIN(MAX({s.at(wacc_row, 1)},{low}),{high}),4)"
        for name, label, form, source in fields:
            s.text(s.row, 0, label)
            for col, (title, values) in enumerate(cases.items(), 1):
                if name == "wacc" and title != "My case":
                    middle, floor = s.at(s.row, 2), s.at(lines["terminal_growth"], 2)
                    sign = {"Bear": "+", "Bull": "-"}.get(title)
                    formula = f"MAX({middle}{sign}0.01,{floor}+0.02)" if sign else base
                    s.formula(s.row, col, formula, values[name], form, bg_color=_PALE)
                else:
                    s.input(s.row, col, values[name], form, bg_color=_PALE)
            cells = f"{s.at(s.row, 1)}:{s.at(s.row, used - 1)}"
            formula = f"INDEX({cells},1,MATCH({case},{names},0))"
            s.formula(s.row, used, formula, getattr(chosen, name), form, bold=True)
            s.text(s.row, used + 1, source, italic=True, font_color="#666666")
            a[name] = s.at(s.row, used)
            s.row += 1
        s.row += 1

        # Where the forecast begins and where it ends.
        s.heading("Starting point and long-run levels", "")
        levels: dict[str, str] = {}
        final = dcf.long_run_levels(start, chosen)
        for name, label, number, form in (
            ("margin", "Operating margin now, before one-off charges", start.margin, _PERCENT),
            ("property", "Property and equipment to revenue", start.property_ratio, _PERCENT),
            (
                "amortization",
                "Amortisation of intangibles to revenue",
                start.amortization,
                _PERCENT,
            ),
            (
                "claims",
                "Net debt and other claims, $ millions",
                start.net_claims / _MILLION,
                _WHOLE,
            ),
            ("shares", "Shares, millions", start.shares / _MILLION, _WHOLE),
        ):
            s.text(s.row, 0, label)
            s.input(s.row, 1, number, form)
            levels[name] = s.at(s.row, 1)
            s.row += 1
        property_, growth = levels["property"], a["terminal_growth"]
        for name, label, formula, number in (
            ("upkeep", "Investment that long-run growth needs, to revenue",
             f"{property_}*{growth}/(1+{growth})", final.upkeep),
            ("capex", "Capital expenditure to revenue, year 10",
             f"MIN({a['capex']},MAX(0,{a['depreciation']}+{{upkeep}}))", final.capex),
            ("depreciation", "Depreciation to revenue, year 10",
             "MAX(0,{capex}-{upkeep})", final.depreciation),
            ("ending", "Amortisation that ends, to revenue",
             f"MIN({levels['amortization']},MAX(0,{a['depreciation']}-{{depreciation}}))",
             final.ending),
        ):  # fmt: skip
            s.text(s.row, 0, label)
            s.formula(s.row, 1, formula.format(**levels), number, _PERCENT)
            levels[name] = s.at(s.row, 1)
            s.row += 1
        s.row += 1

        self._forecast(s, start, chosen, result, a, levels, final)

    def _forecast(
        self,
        s: _Sheet,
        start: dcf.Start,
        chosen: dcf.Assumptions,
        result: dcf.Valuation,
        a: dict[str, str],
        levels: dict[str, str],
        long_run: dcf.Levels,
    ) -> None:
        years = dcf.YEARS
        after = years + 2
        s.heading(
            "Forecast, $ millions", "Last 12 months", *(f"Year {n}" for n in range(1, years + 1)),
            "After",
        )  # fmt: skip
        top = s.row
        labels = (
            "Year", "Revenue growth", "Revenue", "Operating margin", "Operating income", "Tax",
            "Depreciation to revenue", "Depreciation", "Capital expenditure to revenue",
            "Capital expenditure", "Increase in working capital", "Free cash flow",
            "Years until it arrives", "Discount factor", "Present value",
        )  # fmt: skip
        (number, growth, revenue, margin, income, tax, dep_share, depreciation, capex_share, capex,
         working, cash, period, factor, present) = range(top, top + len(labels))  # fmt: skip
        strong = {revenue, income, cash, present}
        for row, label in enumerate(labels, top):
            s.text(row, 0, label, bold=row in strong)
        s.formula(revenue, 1, self.refs["latest_revenue"], start.revenue / _MILLION, bold=True)
        s.formula(margin, 1, levels["margin"], start.margin, _PERCENT)

        path = [*dcf.growth_path(chosen), chosen.terminal_growth]
        before = start.revenue
        for n in range(1, years + 2):
            col = n + 1
            last = n > years

            def here(row: int, shift: int = 0, col: int = col) -> str:
                return f"{xl_col_to_name(col + shift)}{row + 1}"

            year = here(number)
            rate = path[n - 1]
            sales = before * (1 + rate)
            if last:
                profit = sales * (chosen.margin + long_run.ending)
                wear, spent = sales * long_run.depreciation, sales * long_run.capex
                taxed = max(0.0, profit) * chosen.tax_rate
                extra = (sales - before) * chosen.working_capital
                free = profit - taxed + wear - spent - extra
                s.text(number, col, "After", align="right")
                formulas = {
                    growth: a["terminal_growth"],
                    margin: f"{a['margin']}+{levels['ending']}",
                    dep_share: levels["depreciation"],
                    capex_share: levels["capex"],
                }
            else:
                found = result.years[n - 1]
                profit, taxed, wear = found.operating_income, found.tax, found.depreciation
                spent, extra, free = found.capex, found.working_capital, found.free_cash_flow
                s.sheet.write_number(number, col, n, s.style(num_format="0"))
                line = f"{a['capex']}+({levels['capex']}-{a['capex']})*{year}/{years}"
                needed = (
                    f"{here(dep_share)}-{levels['ending']}*(1-{year}/{years})"
                    f"+{levels['property']}*{here(growth)}/(1+{here(growth)})"
                )
                fade = f"MAX(0,{year}-{dcf.HOLD})/{years - dcf.HOLD}"
                formulas = {
                    growth: f"IF({year}=1,{a['first_growth']},IF({year}=2,{a['second_growth']},"
                    f"{a['growth']}+({a['terminal_growth']}-{a['growth']})*{fade}))",
                    margin: f"{levels['margin']}+({a['margin']}-{levels['margin']})"
                    f"*MIN(1,{year}/{dcf.HOLD})+{levels['ending']}*{year}/{years}",
                    dep_share: f"{a['depreciation']}"
                    f"+({levels['depreciation']}-{a['depreciation']})*{year}/{years}",
                    capex_share: f"IF({here(growth)}>0,MAX({line},{needed}),{line})",
                }
                discount = 1 / (1 + chosen.wacc) ** (n - 0.5)
                s.formula(period, col, f"{year}-0.5", n - 0.5, "0.0")
                s.formula(factor, col, f"1/(1+{a['wacc']})^{here(period)}", discount, "0.000")
                s.formula(
                    present, col, f"{here(cash)}*{here(factor)}", found.present_value / _MILLION,
                    bold=True,
                )  # fmt: skip
            results = {
                growth: rate, margin: profit / sales, dep_share: wear / sales,
                capex_share: spent / sales,
            }  # fmt: skip
            for row, formula in formulas.items():
                s.formula(row, col, formula, results[row], _PERCENT)
            for row, formula, amount in (
                (revenue, f"{here(revenue, -1)}*(1+{here(growth)})", sales),
                (income, f"{here(revenue)}*{here(margin)}", profit),
                (tax, f"-MAX(0,{here(income)})*{a['tax_rate']}", -taxed),
                (depreciation, f"{here(revenue)}*{here(dep_share)}", wear),
                (capex, f"-{here(revenue)}*{here(capex_share)}", -spent),
                (working, f"-({here(revenue)}-{here(revenue, -1)})*{a['working_capital']}", -extra),
                (cash, f"{here(income)}+{here(tax)}+{here(depreciation)}+{here(capex)}"
                       f"+{here(working)}", free),
            ):  # fmt: skip
                s.formula(row, col, formula, amount / _MILLION, bold=row in strong)
            before = sales
        s.row = top + len(labels) + 1

        def across(row: int) -> str:
            return f"{s.at(row, 2)}:{s.at(row, years + 1)}"

        s.heading("Value", "$ millions")
        wacc, forever = a["wacc"], a["terminal_growth"]
        ebitda = f"({s.at(income, years + 1)}+{s.at(depreciation, years + 1)})"
        perpetuity = f"{s.at(cash, after)}/({{w}}-{forever})*(1+{{w}})^0.5/(1+{{w}})^{years}"
        multiple = f"{{m}}*{ebitda}/(1+{{w}})^{years}"
        tenth = result.years[-1]
        ten = tenth.operating_income + tenth.depreciation
        cells: dict[str, str] = {}
        in_millions = {
            "forecast": ("Present value of the forecast", f"SUM({across(present)})",
                         result.enterprise_value - result.terminal_value),
            "perpetuity": ("After year 10, as a growing perpetuity", perpetuity.format(w=wacc),
                           result.by_growth),
            "multiple": ("After year 10, sold at the exit multiple",
                         f"MAX(0,{multiple.format(w=wacc, m=a['exit_multiple'])})",
                         result.by_multiple or 0.0),
            "terminal": ("After year 10, average of the two",
                         f"IF({ebitda}>0,AVERAGE({{perpetuity}},{{multiple}}),{{perpetuity}})",
                         result.terminal_value),
            "enterprise": ("Enterprise value", "{forecast}+{terminal}", result.enterprise_value),
            "claims": ("Less net debt and other claims", f"-{levels['claims']}", -start.net_claims),
            "equity": ("Value of the shares", "{enterprise}+{claims}", result.equity_value),
        }  # fmt: skip
        for name, (label, formula, amount) in in_millions.items():
            strong_row = name in ("enterprise", "equity")
            s.text(s.row, 0, label, bold=strong_row)
            s.formula(s.row, 1, formula.format(**cells), amount / _MILLION, _WHOLE, bold=strong_row)
            cells[name] = s.at(s.row, 1)
            s.row += 1
        s.text(s.row, 0, "Value per share", bold=True)
        s.formula(
            s.row, 1, f"{cells['equity']}/{levels['shares']}", result.per_share, _MONEY,
            bold=True, bg_color=_PALE, top=1,
        )  # fmt: skip
        self.refs["cash_flow_value"] = s.ref(s.row, 1)
        value = s.at(s.row, 1)
        s.row += 1
        s.text(s.row, 0, "Share price")
        s.input(s.row, 1, self.price, _MONEY)
        s.text(s.row + 1, 0, "Value against the price")
        s.formula(s.row + 1, 1, f"{value}/{s.at(s.row, 1)}-1", result.per_share / self.price - 1,
                  _PERCENT)  # fmt: skip
        s.text(s.row + 2, 0, "Share of the value after year 10")
        s.formula(
            s.row + 2, 1, "IF({enterprise}>0,{terminal}/{enterprise},0)".format(**cells),
            result.terminal_share or 0.0, _PERCENT,
        )  # fmt: skip
        s.text(s.row + 3, 0, "EV/EBITDA that the perpetuity amounts to")
        s.formula(
            s.row + 3, 1,
            f"IF({ebitda}>0,{cells['perpetuity']}*(1+{wacc})^{years}/{ebitda},0)",
            result.implied_multiple or 0.0, _TIMES,
        )  # fmt: skip
        s.row += 5

        # Each cell works the value out again, which is possible as neither changes the cash flows.
        steps = (-2, -1, 0, 1, 2)
        s.heading("Value per share by discount rate and exit multiple", *("" for _ in steps))
        head = s.row
        s.text(head, 0, "Discount rate, against exit multiple", italic=True, font_color="#666666")
        for col, step in enumerate(steps, 1):
            other = chosen.exit_multiple + 2 * step
            s.formula(head, col, f"{a['exit_multiple']}+{2 * step}", other, _TIMES, bold=True)
        for line_, step in enumerate(steps, 1):
            row = head + line_
            rate = chosen.wacc + step / 100
            s.formula(row, 0, f"{wacc}+{step / 100}", rate, _PERCENT, bold=True, align="right")
            for col, other in enumerate(steps, 1):
                w, m = f"$A{row + 1}", f"{xl_col_to_name(col)}${head + 1}"
                flows = f"SUMPRODUCT({across(cash)},1/(1+{w})^{across(period)})"
                end = (
                    f"IF({ebitda}>0,({perpetuity.format(w=w)}+{multiple.format(w=w, m=m)})/2,"
                    f"{perpetuity.format(w=w)})"
                )
                formula = (
                    f"IF({w}>{forever},({flows}+{end}-{levels['claims']})/{levels['shares']},0)"
                )
                shown = _per_share(
                    start, result, chosen, rate, chosen.exit_multiple + 2 * other, ten
                )
                marked = {"bg_color": _PALE, "bold": True} if step == other == 0 else {}
                s.formula(row, col, formula, shown, _MONEY, **marked)
        s.row = head + len(steps) + 2
        s.note("Cash arrives through the year, so it is discounted from the middle of each.")
        s.note("Share-based pay is treated as a cost. Leases aren't counted as debt.")

    # Comparable companies

    def _comps(self, s: _Sheet) -> None:
        comps, snapshot = self.report["comps"], self.report["snapshot"]
        columns = (
            ("Ticker", None, "@"), ("Market value, $m", "market_cap", _WHOLE),
            ("Enterprise value, $m", "enterprise_value", _WHOLE), ("P/E", "pe", _TIMES),
            ("EV/EBITDA", "ev_ebitda", _TIMES), ("P/S", "ps", _TIMES), ("P/B", "pb", _TIMES),
            ("Free cash flow yield", "fcf_yield", _PERCENT), ("Revenue growth", "growth", _PERCENT),
            ("Operating margin", "operating_margin", _PERCENT),
        )  # fmt: skip
        s.sheet.set_row(s.row, 28)
        s.heading("Company", *(label for label, *_ in columns))
        s.sheet.freeze_panes(s.row, 1)

        def line(row: dict[str, Any], **options: Any) -> None:  # noqa: ANN401
            s.text(s.row, 0, row["name"], **options)
            s.text(s.row, 1, row["ticker"], align="right", **options)
            for col, (_, name, form) in enumerate(columns[1:], 2):
                value = row[str(name)]
                if value is not None and name in ("market_cap", "enterprise_value"):
                    value /= _MILLION
                s.input(s.row, col, value, form, **options)
            s.row += 1

        first = s.row
        for row in comps["rows"]:
            line(row)
        last = s.row - 1
        if not comps["rows"]:
            s.note("No similar companies were found.")
        quartiles: dict[str, dict[int, int]] = {}
        for label, share in (("25th percentile", 25), ("Median", 50), ("75th percentile", 75)):
            s.text(s.row, 0, label, bold=True, top=1 if share == 25 else 0)
            for col, (_, name, form) in enumerate(columns[1:], 2):
                known = [row[str(name)] for row in comps["rows"] if row[str(name)] is not None]
                if not known or name in ("market_cap", "enterprise_value"):
                    continue
                cells = f"{s.at(first, col)}:{s.at(last, col)}"
                value = _percentile(known, share / 100)
                s.formula(s.row, col, f"PERCENTILE({cells},{share / 100})", value, form,
                          bold=True, top=1 if share == 25 else 0)  # fmt: skip
                quartiles.setdefault(str(name), {})[share] = s.row
            s.row += 1
        line(comps["own"], bg_color=_PALE)
        s.row += 1

        if comps["implied"]:
            s.heading("Price implied by similar companies", "Figure, $m", "Low", "Middle", "High")
            multiples = snapshot["multiples"]
            claims = (multiples["enterprise_value"] - multiples["market_cap"]) / _MILLION
            facts = s.row + len(comps["implied"]) + 1
            shares_cell, claims_cell = s.at(facts, 1), s.at(facts + 1, 1)
            latest = self.report["business"]["latest"]
            bases = {
                "P/E": ("pe", "net_income", latest["net_income"]),
                "EV/EBITDA": ("ev_ebitda", "ebitda",
                              (latest["operating_income"] or 0) + (latest["depreciation"] or 0)),
                "P/S": ("ps", "revenue", latest["revenue"]),
                "P/B": ("pb", "equity", latest["equity"]),
            }  # fmt: skip
            for row in comps["implied"]:
                key, base, amount = bases[row["multiple"]]
                s.text(s.row, 0, row["multiple"])
                s.formula(s.row, 1, self.refs[f"latest_{base}"], amount / _MILLION)
                col = next(i for i, (_, name, _f) in enumerate(columns, 1) if name == key)
                less = f"-{claims_cell}" if key == "ev_ebitda" else ""
                for place, part, end in (
                    (2, 25, "low"),
                    (3, 50, "price"),
                    (4, 75, "high"),
                ):
                    multiple = s.at(quartiles[key][part], col)
                    formula = f"({multiple}*{s.at(s.row, 1)}{less})/{shares_cell}"
                    s.formula(s.row, place, formula, row[end], _MONEY, bold=part == 50)
                s.row += 1
            s.row = facts
            s.text(s.row, 0, "Shares, millions")
            s.input(s.row, 1, snapshot["shares"] / _MILLION)
            s.text(s.row + 1, 0, "Net debt and other claims, $ millions")
            s.input(s.row + 1, 1, claims)
            s.row += 3
        s.note("Over the last twelve months. A multiple of a loss is left out as n/a.")

    # Segments

    def _segments(self) -> None:
        breakdowns = self.report["business"]["breakdowns"]
        if not breakdowns:
            return
        s = self.add("Segments", "Revenue breakdown, $ millions")
        for split in breakdowns:
            s.heading(split["axis"].capitalize(), *(f"FY{year[:4]}" for year in split["years"]))
            first = s.row
            for row in split["rows"]:
                s.text(s.row, 0, row["name"])
                for col, value in enumerate(row["values"], 1):
                    s.input(s.row, col, None if value is None else value / _MILLION)
                s.row += 1
            s.text(s.row, 0, "Total", bold=True, top=1)
            for col in range(1, len(split["years"]) + 1):
                total = sum(row["values"][col - 1] or 0.0 for row in split["rows"])
                cells = f"{s.at(first, col)}:{s.at(s.row - 1, col)}"
                s.formula(s.row, col, f"SUM({cells})", total / _MILLION, bold=True, top=1)
            s.row += 2
        s.note("Source: annual reports. Groups shown next to their members are left out.")

    # Opinions

    def _street(self) -> None:
        street = self.report["street"]
        if not street:
            return
        s = self.add(STREET, "Wall Street")
        s.heading("Consensus", "")
        for label, value, form in (
            ("Analysts", street["analysts"], "0"),
            ("Average rating, from 1 (strong buy) to 5 (strong sell)", street["rating"], "0.0"),
            ("Average target", street["target"], _MONEY),
            ("Lowest target", street["target_low"], _MONEY),
            ("Highest target", street["target_high"], _MONEY),
            ("Median of each firm's latest target, last 90 days", street["recent_target"], _MONEY),
            ("Shares sold short, of those that trade", street["short_share"], _PERCENT),
        ):
            s.text(s.row, 0, label)
            s.input(s.row, 1, value, form)
            if label == "Average target":
                self.refs["street_target"] = s.ref(s.row, 1)
            s.row += 1
        s.row += 1
        s.sheet.set_row(s.row, 28)
        s.heading("Estimates", "EPS", "Lowest", "Highest", "EPS growth", "Revenue, $m",
                  "Revenue growth", "Analysts")  # fmt: skip
        for row in street["estimates"]:
            s.text(s.row, 0, row["period"])
            revenue = row["revenue"] and row["revenue"] / _MILLION
            for col, (value, form) in enumerate(
                ((row["eps"], _MONEY), (row["eps_low"], _MONEY), (row["eps_high"], _MONEY),
                 (row["eps_growth"], _PERCENT), (revenue, _WHOLE),
                 (row["revenue_growth"], _PERCENT), (row["analysts"], "0")), 1,
            ):  # fmt: skip
                s.input(s.row, col, value, form)
            s.row += 1
        s.row += 1
        s.heading("Earnings surprises", "Actual EPS", "Estimate", "Surprise")
        for row in street["surprises"]:
            s.day(s.row, 0, row["quarter"], "left")
            s.input(s.row, 1, row["actual"], _MONEY)
            s.input(s.row, 2, row["estimate"], _MONEY)
            if row["estimate"]:
                formula = f"({s.at(s.row, 1)}-{s.at(s.row, 2)})/ABS({s.at(s.row, 2)})"
                value = (row["actual"] - row["estimate"]) / abs(row["estimate"])
                s.formula(s.row, 3, formula, value, _PERCENT)
            s.row += 1
        s.row += 1
        s.heading("Latest changes by firm", "Date", "Change", "Rating", "Before", "Target",
                  "Before")  # fmt: skip
        for row in street["actions"]:
            s.text(s.row, 0, row["firm"])
            s.day(s.row, 1, row["day"])
            s.text(s.row, 2, row["action"])
            s.text(s.row, 3, row["rating"] or "", align="right")
            s.text(s.row, 4, row["rating_before"] or "", align="right")
            s.input(s.row, 5, row["target"], _MONEY)
            s.input(s.row, 6, row["target_before"], _MONEY)
            s.row += 1
        s.row += 1
        s.note("Source: Yahoo Finance, which can be late or wrong.")

    def _news(self) -> None:
        news = self.report["sentiment"]
        if not news or news["reason"] is not None:
            return
        s = self.add(NEWS, "News sentiment")
        s.sheet.set_column(0, 0, 90, s.style())
        s.heading("Score", "")
        s.text(s.row, 0, "News score, where 50 is neutral")
        s.input(s.row, 1, news["score"], "0.0")
        self.refs["news_score"] = s.ref(s.row, 1)
        s.row += 2
        s.heading("Summary")
        s.text(s.row, 0, news["summary"], text_wrap=True)
        s.sheet.set_row(s.row, 15 * (len(news["summary"]) // 95 + 1))
        s.row += 2
        for title, points in (("Positives", news["positives"]), ("Concerns", news["concerns"])):
            s.heading(title)
            for point in points:
                s.text(s.row, 0, point["text"], text_wrap=True)
                s.row += 1
            s.row += 1
        s.heading("Headlines", "Date", "Label", "Source")
        for item in news["items"]:
            s.link(s.row, 0, item["link"], item["title"])
            s.day(s.row, 1, item["day"])
            s.text(s.row, 2, item["stance"], align="right")
            s.text(s.row, 3, item["source"])
            s.row += 1
        s.row += 1
        s.note(
            f"Labels and summary by AI ({news['model']}). A fixed rule turns them into the score."
        )

    # The target and the rating

    def _target(self, s: _Sheet) -> None:
        assert self.rating is not None
        rating = self.rating
        s.sheet.set_column(0, 0, 44, s.style())
        dividends = self.report["snapshot"]["dividend_yield"]
        required = rating["cost_of_equity"]
        ahead = 1 + required - dividends
        s.heading("Inputs", "")
        for label, value, form in (
            ("Share price", self.price, _MONEY),
            ("Dividend yield", dividends, _PERCENT),
            ("Return that investors require", required, _PERCENT),
            ("Part of the gap that closes in a year", CLOSING, "0%"),
        ):
            s.text(s.row, 0, label)
            if label.startswith("Return"):
                self.refs["required"] = s.ref(s.row, 1)
            if label.startswith("Return") and "cost_of_equity" in self.refs:
                s.formula(s.row, 1, self.refs["cost_of_equity"], value, form)
            elif label.startswith("Part"):
                s.input(s.row, 1, value, form, bg_color=_PALE)
            else:
                s.input(s.row, 1, value, form)
            s.row += 1
        price, yield_, rate, closing = (s.at(s.row - 4 + n, 1) for n in range(4))
        s.text(s.row, 0, "Price in 12 months at the required return")
        expected = s.at(s.row, 1)
        s.formula(s.row, 1, f"{price}*(1+{rate}-{yield_})", self.price * ahead, _MONEY)
        s.row += 2

        s.heading("Method", "Weight", "In 12 months", "Against price")
        first = s.row
        for method in rating["methods"]:
            name, value = method["name"], method["value"]
            s.text(s.row, 0, name)
            s.input(s.row, 1, method["weight"], _PERCENT, bg_color=_PALE)
            if name == CASH_FLOW_NAME and "cash_flow_value" in self.refs:
                formula = f"{self.refs['cash_flow_value']}*(1+{rate}-{yield_})"
                s.formula(s.row, 2, formula, value, _MONEY)
            elif name == NEWS_NAME and "news_score" in self.refs:
                effect = f"{NEWS_EFFECT}*({self.refs['news_score']}-50)/50"
                s.formula(s.row, 2, f"{expected}*(1+{effect})", value, _MONEY)
            else:
                s.input(s.row, 2, value, _MONEY)
            s.formula(s.row, 3, f"{s.at(s.row, 2)}/{price}-1", value / self.price - 1, _PERCENT)
            s.text(s.row, 4, method["detail"], italic=True, font_color="#666666")
            s.row += 1
        weights, values = (f"{s.at(first, col)}:{s.at(s.row - 1, col)}" for col in (1, 2))
        s.text(s.row, 0, "Total weight", top=1)
        s.formula(s.row, 1, f"SUM({weights})", 1.0, _PERCENT, top=1)
        s.row += 2
        s.heading("Result", "")
        usable = f"({values}>0)*{weights}"
        result = s.row
        fair, target, upside = (s.at(result + n, 1) for n in range(3))
        for label, formula, value, form, key in (
            ("Fair value in 12 months", f"SUMPRODUCT({usable}*{values})/SUMPRODUCT({usable})",
             rating["fair_value"], _MONEY, "fair"),
            ("12-month price target", f"{expected}+{closing}*({fair}-{expected})",
             rating["target"], _MONEY, "target"),
            ("Upside", f"{target}/{price}-1", rating["upside"], _PERCENT, "upside"),
            ("Expected return with dividends", f"{upside}+{yield_}", rating["expected_return"],
             _PERCENT, "expected"),
        ):  # fmt: skip
            s.text(s.row, 0, label, bold=True)
            marked = {"bg_color": _PALE} if key == "target" else {}
            s.formula(s.row, 1, formula, value, form, bold=True, **marked)
            self.refs[key] = s.ref(s.row, 1)
            s.row += 1
        s.row += 1
        s.note("A method with a negative value is left out, and its weight goes to the others.")
        self._ranges(s)

    def _ranges(self, s: _Sheet) -> None:
        """Add the chart that banks call a football field."""
        report, street = self.report, self.report["street"]
        rows: list[tuple[str, float, float]] = [
            ("12-month price range", report["snapshot"]["low"], report["snapshot"]["high"])
        ]
        if street and street["target_low"] and street["target_high"]:
            rows.append(("Wall Street targets", street["target_low"], street["target_high"]))
        if self.model:
            cases = {c["name"]: c["per_share"] for c in self.model["scenarios"]}
            rows.append(("Cash flow model, bear to bull", cases["bear"], cases["bull"]))
        rows += [
            (f"{row['multiple']} of similar companies", row["low"], row["high"])
            for row in report["comps"]["implied"]
        ]
        s.row += 1
        s.heading("Ranges of value", "Low", "High", "Width")
        first = s.row
        for label, low, high in rows:
            s.text(s.row, 0, label)
            s.input(s.row, 1, max(0.0, low), _MONEY)
            s.input(s.row, 2, max(0.0, high), _MONEY)
            s.formula(
                s.row, 3, f"{s.at(s.row, 2)}-{s.at(s.row, 1)}", max(0.0, high) - max(0.0, low),
                _MONEY,
            )  # fmt: skip
            s.row += 1
        s.note("As of the report. These don't change with the model.")
        chart = self.book.add_chart({"type": "bar", "subtype": "stacked"})
        for col, fill in ((1, {"none": True}), (3, {"color": _ACCENT})):
            chart.add_series({
                "name": [s.name, first - 1, col],
                "categories": [s.name, first, 0, first + len(rows) - 1, 0],
                "values": [s.name, first, col, first + len(rows) - 1, col],
                "fill": fill,
                "border": {"none": True},
                "gap": 60,
            })  # fmt: skip
        self._finish(chart, f"Ranges of value per share, at a price of ${self.price:,.2f}")
        chart.set_legend({"none": True})
        chart.set_y_axis({"reverse": True})
        chart.set_x_axis({
            "num_format": "$#,##0",
            "major_gridlines": {"visible": True, "line": {"color": "#E5E5E5"}},
        })  # fmt: skip
        s.sheet.insert_chart(s.row + 1, 0, chart)

    def _rating(self, s: _Sheet) -> None:
        assert self.rating is not None
        rating = self.rating
        s.heading("Component", "Weight", "Score", "Adds")
        first = s.row
        for part in rating["components"]:
            s.text(s.row, 0, part["label"])
            s.input(s.row, 1, part["weight"], _PERCENT, bg_color=_PALE)
            score = part["score"]
            if part["name"] == VALUATION:
                gap = f"{self.refs['expected']}-{self.refs['required']}"
                formula = f"MAX(0,MIN(100,50+{POINTS_PER_RETURN}*({gap})))"
                s.formula(s.row, 2, formula, score, "0.0")
            else:
                s.input(s.row, 2, score, "0.0")
            formula = f"{s.at(s.row, 1)}*N({s.at(s.row, 2)})"
            s.formula(s.row, 3, formula, part["weight"] * (score or 0.0), "0.0")
            s.text(s.row, 4, part["description"], italic=True, font_color="#666666")
            s.row += 1
        s.text(s.row, 0, "Score", bold=True, top=1)
        s.formula(s.row, 1, f"SUM({s.at(first, 1)}:{s.at(s.row - 1, 1)})", 1.0, _PERCENT, top=1)
        s.text(s.row, 2, "", top=1)
        cells = f"{s.at(first, 3)}:{s.at(s.row - 1, 3)}"
        s.formula(s.row, 3, f"SUM({cells})", rating["score"], "0.0", bold=True, top=1)
        score_cell = s.at(s.row, 3)
        self.refs["score"] = s.ref(s.row, 3)
        s.row += 1
        s.text(s.row, 0, "Rating", bold=True)
        expected, required = self.refs["expected"], self.refs["required"]
        name, _ = decide(rating["score"], rating["expected_return"], rating["cost_of_equity"])
        s.formula(
            s.row, 3,
            f'IF(AND({score_cell}>={HIGH:g},{expected}>0),"Outperform",'
            f'IF(AND({score_cell}<={LOW:g},{expected}<{required}),"Underperform","Peer Perform"))',
            name, "@", bold=True, align="right", bg_color=_PALE,
        )  # fmt: skip
        self.refs["rating"] = s.ref(s.row, 3)
        s.row += 1
        s.note(f"{HIGH:g} and up is Outperform, and {LOW:g} and below is Underperform. "
               "The target has to agree.")  # fmt: skip
        s.row += 1
        s.heading("Measures", "Company", "Peer median", "Percentile")
        forms = {"percent": _PERCENT, "points": _PERCENT, "times": _TIMES, "number": _NUMBER}
        for row in rating["measures"]:
            s.text(s.row, 0, row["label"])
            s.input(s.row, 1, row["value"], forms[row["format"]])
            s.input(s.row, 2, row["median"], forms[row["format"]])
            s.input(s.row, 3, row["percentile"], "0")
            s.text(s.row, 4, row["description"], italic=True, font_color="#666666")
            s.row += 1
        s.row += 1
        s.note("Percentiles are among similar companies, and higher is always better.")

    # Filings and notes

    def _filings(self) -> None:
        filings = self.report["filings"]
        s = self.add("Filings", "Filings")
        s.heading("Earnings quality checks", "Result")
        for check in filings["quality"]:
            s.text(s.row, 0, check["name"])
            s.text(s.row, 1, check["status"].capitalize(), align="right")
            s.text(s.row, 2, check["detail"], italic=True, font_color="#666666")
            s.row += 1
        s.row += 1
        s.heading("Wording against a year earlier", "Similarity", "Words added", "Words removed")
        for text in filings["texts"]:
            s.link(s.row, 0, text["link"], f"{text['form']} filed {text['filed']}")
            s.row += 1
            for section in text["sections"]:
                s.text(s.row, 0, section["name"], indent=1)
                s.input(s.row, 1, section["similarity"], _PERCENT)
                s.input(s.row, 2, section["words_added"])
                s.input(s.row, 3, section["words_removed"])
                s.row += 1
        s.row += 1
        s.heading("Insider trades", "Date", "Shares", "Price", "Value, $", "Planned")
        for trade in filings["insiders"]["trades"]:
            s.link(s.row, 0, trade["link"], f"{trade['owner']} ({trade['role']})")
            s.day(s.row, 1, trade["day"])
            s.input(s.row, 2, trade["shares"])
            s.input(s.row, 3, trade["price"], _MONEY)
            s.input(s.row, 4, trade["value"])
            s.text(s.row, 5, "Yes" if trade["planned"] else "No", align="right")
            s.row += 1
        s.row += 1
        owners = filings["ownership"]
        if owners:
            s.heading("Largest fund holdings", "Shares", "Quarter before", "Part of company")
            for row in owners["largest"]:
                s.text(s.row, 0, row["manager"])
                s.input(s.row, 1, row["shares"])
                s.input(s.row, 2, row["before"])
                s.input(s.row, 3, row["part"], _PERCENT)
                s.row += 1
            s.row += 1
        s.note("Source: SEC filings. Trades are open-market purchases and sales only.")

    def _notes(self) -> None:
        notes = self.report["notes"]
        if not any(notes[name] for name in ("thesis", "catalysts", "risks")):
            return
        s = self.add("Notes", "Notes")
        s.sheet.set_column(0, 0, 110, s.style())
        for name in ("thesis", "catalysts", "risks"):
            s.heading(name.capitalize())
            for paragraph in (notes[name] or "Nothing written.").splitlines():
                s.text(s.row, 0, paragraph, text_wrap=True)
                s.sheet.set_row(s.row, 15 * (len(paragraph) // 115 + 1))
                s.row += 1
            s.row += 1


def _per_share(
    start: dcf.Start,
    result: dcf.Valuation,
    a: dcf.Assumptions,
    wacc: float,
    multiple: float,
    ebitda: float,
) -> float:
    """Value the same cash flows at another discount rate and exit multiple."""
    if wacc <= a.terminal_growth:
        return 0.0
    years = dcf.YEARS
    flows = sum(y.free_cash_flow / (1 + wacc) ** (n + 0.5) for n, y in enumerate(result.years))
    old, new = a.wacc, wacc
    forever = (
        result.by_growth * (1 + old) ** (years - 0.5) * (old - a.terminal_growth)
        / (new - a.terminal_growth) / (1 + new) ** (years - 0.5)
    )  # fmt: skip
    sold = multiple * ebitda / (1 + new) ** years
    terminal = (forever + sold) / 2 if ebitda > 0 else forever
    return float((flows + terminal - start.net_claims) / start.shares)


def _percentile(values: Sequence[float], share: float) -> float:
    """Interpolate between neighbours, as both Excel and NumPy do."""
    ordered = sorted(values)
    place = share * (len(ordered) - 1)
    below = int(place)
    above = min(below + 1, len(ordered) - 1)
    return ordered[below] + (ordered[above] - ordered[below]) * (place - below)


def workbook_name(report: dict[str, Any]) -> str:
    """Return a file name with the ticker and the day of the report."""
    return f"{report['ticker']}-tearsheet-{date.fromisoformat(report['created'][:10])}.xlsx"
