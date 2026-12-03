"""Company figures, the cash flow model, multiples, peers and earnings quality."""

from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from tearsheet.data.cache import Cache
from tearsheet.data.company import Filing
from tearsheet.research import dcf
from tearsheet.research.company import measure_beta
from tearsheet.research.comps import Company, compare
from tearsheet.research.dcf import Assumptions, Start
from tearsheet.research.financials import (
    Financials,
    Year,
    debt_is_known,
    load_financials,
    total_debt,
)
from tearsheet.research.industry import FINANCE, OTHER, find_peers, sector_of
from tearsheet.research.quality import check_quality
from tests.markets import make_market
from tests.test_fundamentals import Row, company
from tests.test_prices import price_frame

_EMPTY = dict.fromkeys(Year.__dataclass_fields__)


def year(end: int = 2025, **figures: float | None) -> Year:
    return Year(**(_EMPTY | {"end": date(end, 12, 31)} | figures))  # type: ignore[arg-type]


def financials(latest: Year, *years: Year, **changes: Any) -> Financials:  # noqa: ANN401
    plain = Financials(
        latest=latest,
        years=list(years) or [latest],
        shares=10.0,
        debt=0.0,
        cash=0.0,
        minority_interest=0.0,
        preferred_stock=0.0,
        working_capital=None,
        amortization=None,
    )
    return replace(plain, **changes)


# The cash flow model

FLAT = Assumptions(
    first_growth=0.0,
    second_growth=0.0,
    growth=0.0,
    terminal_growth=0.0,
    margin=0.2,
    tax_rate=0.25,
    wacc=0.1,
    capex=0.05,
    depreciation=0.05,
    working_capital=0.1,
    exit_multiple=5.0,
)
START = Start(
    revenue=1000.0,
    margin=0.2,
    property_ratio=0.5,
    amortization=0.0,
    net_claims=500.0,
    shares=10.0,
)


def test_a_company_that_never_grows_is_worth_a_perpetuity() -> None:
    result = dcf.value(START, FLAT)
    # 1,000 of revenue leaves 150 a year after tax. 150 forever at 10% is worth 1,500, and half a
    # year's return more because it arrives through the year.
    assert [y.free_cash_flow for y in result.years] == pytest.approx([150.0] * 10)
    forever = 1500 * 1.1**0.5
    assert result.by_growth == pytest.approx(forever / 1.1**10)
    assert result.by_multiple == pytest.approx(5 * 250 / 1.1**10)  # EBITDA is 200 + 50.
    terminal = (forever + 1250) / 2 / 1.1**10
    assert result.enterprise_value == pytest.approx(forever * (1 - 1.1**-10) + terminal)
    assert result.per_share == pytest.approx((result.enterprise_value - 500) / 10)
    assert result.implied_multiple == pytest.approx(forever / 250)
    # Sold at that multiple, both estimates agree.
    same = dcf.value(START, replace(FLAT, exit_multiple=forever / 250))
    assert same.enterprise_value == pytest.approx(forever)


def test_one_year_of_the_forecast_by_hand() -> None:
    start = replace(START, margin=0.1)
    a = replace(FLAT, first_growth=0.1, capex=0.12, terminal_growth=0.02)
    first = dcf.value(start, a).years[0]
    assert first.revenue == pytest.approx(1100)
    assert first.operating_income == pytest.approx(1100 * 0.12)  # A fifth of the way to 20%.
    assert first.tax == pytest.approx(33)
    assert first.depreciation == pytest.approx(55)
    # Spending falls a tenth of the way to what wears out, plus 2% more property.
    final = 0.05 + 0.5 * 0.02 / 1.02
    assert first.capex == pytest.approx(1100 * (0.12 + (final - 0.12) / 10))
    assert first.working_capital == pytest.approx(10)
    assert first.free_cash_flow == pytest.approx(132 - 33 + 55 - first.capex - 10)
    assert first.present_value == pytest.approx(first.free_cash_flow / 1.1**0.5)


def test_growth_follows_its_path_and_must_be_paid_for() -> None:
    a = replace(
        FLAT, first_growth=0.3, second_growth=0.2, growth=0.1, terminal_growth=0.02, wacc=0.09
    )
    years = dcf.value(START, a).years
    growth = np.array([y.revenue for y in years]) / [1000, *(y.revenue for y in years[:-1])] - 1
    expected = [0.3, 0.2, 0.1, 0.1, 0.1, 0.084, 0.068, 0.052, 0.036, 0.02]
    assert growth == pytest.approx(expected)
    # Property stays at half of revenue only if capex beats depreciation by its growth.
    for year_, rate in zip(years, expected, strict=True):
        assert year_.capex - year_.depreciation >= 0.5 * year_.revenue * rate / (1 + rate) - 1e-9
    last = years[-1]
    assert last.capex - last.depreciation == pytest.approx(0.5 * last.revenue * 0.02 / 1.02)


def test_the_margin_rises_as_acquired_intangibles_are_written_off() -> None:
    start = replace(START, property_ratio=0.0, amortization=0.04)
    years = dcf.value(start, replace(FLAT, depreciation=0.10, capex=0.05)).years
    # Depreciation falls from 10% to the 5% that is spent, and 4 points of that are amortisation.
    assert years[-1].depreciation == pytest.approx(50)
    assert years[-1].operating_income == pytest.approx(240)
    # Without acquisitions, it only means that too little is being spent.
    plain = dcf.value(replace(start, amortization=0.0), replace(FLAT, depreciation=0.1)).years
    assert plain[-1].operating_income == pytest.approx(200)


def test_losses_are_not_taxed() -> None:
    result = dcf.value(START, replace(FLAT, margin=-0.1))
    assert result.years[-1].tax == 0
    assert result.terminal_share is None
    assert result.by_multiple is None  # Nobody pays a multiple of a loss.
    assert result.terminal_value == result.by_growth


@pytest.mark.parametrize(
    "bad",
    [
        {"growth": 2.0},
        {"wacc": 0.05, "terminal_growth": 0.045},
        {"margin": float("nan")},
        {"exit_multiple": 0.0},
    ],
)
def test_impossible_assumptions(bad: dict[str, float]) -> None:
    with pytest.raises(ValueError, match="must be"):
        replace(FLAT, **bad)


def test_implied_growth_reproduces_the_price() -> None:
    base = replace(FLAT, terminal_growth=0.02)
    same = replace(base, first_growth=0.137, second_growth=0.137, growth=0.137)
    price = dcf.value(START, same).per_share
    assert dcf.implied_growth(START, base, price) == pytest.approx(0.137)
    assert dcf.implied_growth(START, base, 1e9) is None


def test_sensitivity_table() -> None:
    rates, growths, table = dcf.sensitivity(START, FLAT)
    assert (rates[2], growths[2]) == (FLAT.wacc, FLAT.terminal_growth)
    assert table[2][2] == pytest.approx(dcf.value(START, FLAT).per_share)
    column = [row[2] for row in table]
    assert column == sorted(column, key=lambda v: -(v or 0))
    # A combination that can't be valued is left empty.
    low = dcf.sensitivity(START, replace(FLAT, wacc=0.04, terminal_growth=0.025))[2]
    assert low[0][4] is None


def test_cost_of_capital() -> None:
    f = financials(year(interest_expense=6.0), debt=100.0)
    capital = dcf.cost_of_capital(f, market_cap=300.0, beta=1.2, risk_free=0.04, tax_rate=0.25)
    assert capital.cost_of_equity == pytest.approx(0.04 + 1.2 * dcf.EQUITY_PREMIUM)
    assert capital.cost_of_debt == pytest.approx(0.06)
    assert capital.wacc == pytest.approx(0.75 * capital.cost_of_equity + 0.25 * 0.06 * 0.75)
    # Interest far out of line with today's debt isn't believed.
    strange = financials(year(interest_expense=90.0), debt=100.0)
    assert dcf.cost_of_capital(strange, 300.0, 1.2, 0.04, 0.25).cost_of_debt == pytest.approx(0.10)
    # Nor that it borrows as cheaply as the government.
    old_loans = financials(year(interest_expense=2.0), debt=100.0)
    cheap = dcf.cost_of_capital(old_loans, 300.0, 1.2, 0.04, 0.25)
    assert cheap.cost_of_debt == pytest.approx(0.05)


def test_defaults_come_from_the_companys_own_history() -> None:
    years = [
        year(2022 + n, revenue=100 * 1.1**n, operating_income=20 * 1.1**n, capex=5 * 1.1**n)
        for n in range(4)
    ]
    f = financials(years[-1], *years, working_capital=13.31)
    capital = dcf.cost_of_capital(f, 300.0, 1.0, 0.04, 0.21)
    base = dcf.default_assumptions(f, capital)
    assert base.first_growth == base.second_growth == base.growth == pytest.approx(0.1)
    assert (base.margin, base.capex, base.tax_rate) == (0.2, 0.05, 0.21)
    assert base.depreciation == base.capex  # Not reported, so assumed equal.
    assert base.working_capital == pytest.approx(0.1)

    cases = dcf.scenarios(f, base)
    start = dcf.starting_point(f)
    assert start is not None
    bear, middle, bull = (dcf.value(start, cases[k]).per_share for k in ("bear", "base", "bull"))
    assert bear < middle < bull


def test_defaults_follow_analysts_forecasts() -> None:
    years = [year(2024, revenue=90.0), year(2025, revenue=100.0)]
    # Half of fiscal 2026 has passed.
    latest = replace(year(revenue=105.0), end=date(2026, 7, 1))
    f = financials(latest, *years)
    street = {
        "estimates": [
            {"period": "This year", "revenue": 120.0, "revenue_growth": 0.2},
            {"period": "Next year", "revenue": 132.0, "revenue_growth": 0.1},
        ]
    }
    found = dcf.expected_growth(f, street)
    assert found is not None
    # The next twelve months are half of 120 and half of 132.
    assert found == pytest.approx((126 / 105 - 1, 0.1), abs=2e-3)
    capital = dcf.cost_of_capital(f, 300.0, 1.0, 0.04, 0.21)
    base = dcf.default_assumptions(f, capital, street, peer_multiple=30.0)
    assert base.growth == pytest.approx((0.1 + 100 / 90 - 1) / 2, abs=1e-4)
    assert base.exit_multiple == 16  # Today's multiples rarely last ten years.
    assert dcf.default_assumptions(f, capital).exit_multiple == dcf.DEFAULT_MULTIPLE

    # Forecasts that start from a revenue the company never had are about something else.
    assert dcf.expected_growth(replace(f, years=[year(2025, revenue=50.0)]), street) is None
    assert dcf.expected_growth(f, None) is None


def test_very_large_companies_are_not_expected_to_grow_fast_for_long() -> None:
    def later(size: float) -> float:
        years = [year(2022 + n, revenue=size * 1.3**n) for n in range(4)]
        f = financials(years[-1], *years)
        return dcf.default_assumptions(f, dcf.cost_of_capital(f, 1.0, 1.0, 0.04, 0.2)).growth

    assert (later(1e9), later(100e9)) == (0.20, 0.10)


def test_one_off_charges_and_missing_investment() -> None:
    charged = year(
        revenue=100.0,
        operating_income=5.0,
        impairments=10.0,
        restructuring=5.0,
        depreciation=8.0,
        fixed_assets=41.0,
    )
    f = financials(charged)
    start = dcf.starting_point(f)
    assert start is not None
    assert start.margin == pytest.approx(0.20)
    base = dcf.default_assumptions(f, dcf.cost_of_capital(f, 300.0, 1.0, 0.04, 0.21))
    assert base.margin == pytest.approx(0.20)
    assert base.capex == pytest.approx(0.08 + 0.41 * 0.025 / 1.025, abs=1e-4)  # And not zero.

    # The target lies between the latest year and the average, unless the latest was a loss.
    before = [year(2022 + n, revenue=100.0, operating_income=10.0) for n in range(3)]

    def margin(income: float) -> float:
        f = financials(year(revenue=100.0, operating_income=income), *before)
        return dcf.default_assumptions(f, dcf.cost_of_capital(f, 300.0, 1.0, 0.04, 0.2)).margin

    assert (margin(20.0), margin(-30.0)) == pytest.approx((0.15, 0.10))


def test_no_model_without_revenue_or_income() -> None:
    assert dcf.starting_point(financials(year(revenue=100.0))) is None


def test_beta_is_moved_a_third_towards_one() -> None:
    market = np.random.default_rng(3).normal(0.001, 0.01, 700)
    closes = 100 * np.exp(np.cumsum(np.column_stack([1.8 * market, market]), axis=0))
    assert measure_beta(make_market(closes)) == pytest.approx(2 / 3 * 1.8 + 1 / 3, abs=0.03)
    assert measure_beta(make_market(closes[:100])) is None


# Multiples


def priced(name: str, pe: float, **changes: Any) -> Company:  # noqa: ANN401
    latest = year(
        net_income=100.0, revenue=1000.0, equity=500.0, operating_income=150.0, depreciation=50.0
    )
    return Company(name, name, pe * 10, financials(latest, **changes))


def test_multiples() -> None:
    m = priced("A", 20, debt=700.0, cash=100.0, minority_interest=40.0).multiples()
    assert (m.market_cap, m.enterprise_value) == (2000, 2640)
    assert (m.pe, m.ev_ebitda, m.ps, m.pb) == (20, 13.2, 2, 4)
    odd = financials(year(net_income=-5.0, operating_income=30.0, revenue=20.0))
    assert Company("A", "A", 1.0, odd).multiples().pe is None
    assert Company("A", "A", 1.0, odd).multiples().operating_margin is None


def test_prices_implied_by_peers() -> None:
    own = priced("OWN", 20, debt=500.0)
    table = compare(own, [priced(str(pe), pe) for pe in (10, 20, 30, 40, 50)], finance=False)
    implied = {row["multiple"]: row for row in table["implied"]}
    assert set(implied) == {"P/E", "EV/EBITDA", "P/S"}
    # The middle peer trades at 30 times earnings, and this company earns 10 a share.
    assert [implied["P/E"][k] for k in ("low", "price", "high")] == pytest.approx([200, 300, 400])
    # Enterprise value 3,000 / EBITDA 200 = 15. Times 200 less 500 of debt, over 10 shares.
    assert implied["EV/EBITDA"]["price"] == pytest.approx(250)
    assert table["median"]["pe"] == 30

    bank = compare(own, [priced(str(pe), pe) for pe in (10, 20, 30)], finance=True)
    assert [row["multiple"] for row in bank["implied"]] == ["P/E", "P/B"]
    few = compare(own, [priced("1", 10), priced("2", 20)], finance=False)
    assert few["implied"] == []


# Sectors and peers


@pytest.mark.parametrize(
    ("sic", "sector"),
    [(3571, "Technology"), (2834, "Healthcare"), (6021, FINANCE), (1623, OTHER), (None, OTHER),
     (3711, "Consumer durables"), (3713, "Manufacturing"), (50, OTHER)],
)  # fmt: skip
def test_sectors(sic: int | None, sector: str) -> None:
    assert sector_of(sic) == sector


def test_peers_prefer_the_same_industry_then_similar_size() -> None:
    rows = [
        (1, "OWN", 3571, 100.0),
        (2, "FAR", 3571, 900.0),
        (3, "NEAR", 3571, 110.0),
        (4, "CLOSE", 3572, 100.0),
        (5, "SECTOR", 7372, 100.0),
        (6, "TINY", 3571, 1.0),
        (7, "ELSE", 2834, 100.0),
        (8, "TYPO", 3571, 100.0),
        (9, "BLANK", 3571, np.nan),
    ]
    table = pd.DataFrame(rows, columns=["cik", "ticker", "sic", "revenue"]).assign(assets=100.0)
    table.loc[table["ticker"] == "TYPO", "assets"] = 1.0
    peers = find_peers(table, 1, 3571, 100.0, "revenue")
    assert peers == ["NEAR", "FAR", "CLOSE", "SECTOR"]
    assert find_peers(table, 1, 3571, 100.0, "revenue", count=2) == ["NEAR", "FAR"]
    assert find_peers(table, 1, None, 100.0, "revenue") == []


def test_a_finer_industry_list_comes_first() -> None:
    rows = [(i, f"P{i}", 2834, 100.0 + i) for i in range(2, 7)]
    rows += [(1, "OWN", 3571, 100.0), (8, "CODE", 3571, 100.0), (9, "P2-PA", 2834, 100.0)]
    table = pd.DataFrame(rows, columns=["cik", "ticker", "sic", "revenue"]).assign(assets=100.0)

    def peers(*industry: str) -> list[str]:
        return find_peers(table, 1, 3571, 100.0, "revenue", industry=industry)

    # With enough of them, the industry code no longer matters. Preferred shares aren't companies.
    assert peers("P5", "P4", "P3", "P2", "P2-PA", "OWN") == ["P2", "P3", "P4", "P5"]
    assert peers("P5") == ["P5", "CODE"]


# Figures from filings


def balance(tag: str, value: float) -> Row:
    return (tag, "USD", None, "2024-12-31", value, "2025-02-01")


@pytest.mark.parametrize(
    ("rows", "debt"),
    [
        ({"LongTermDebtNoncurrent": 80, "LongTermDebtCurrent": 15, "CommercialPaper": 5}, 100),
        ({"LongTermDebtNoncurrent": 80, "DebtCurrent": 20, "LongTermDebtCurrent": 15}, 100),
        ({"LongTermDebt": 95, "LongTermDebtCurrent": 15, "CommercialPaper": 5}, 100),
        ({"LongTermNotesPayable": 80, "DebtCurrent": 20}, 100),
        ({"ConvertibleLongTermNotesPayable": 80, "ConvertibleNotesPayableCurrent": 20}, 100),
        ({"DebtAndCapitalLeaseObligations": 100, "LongTermDebtCurrent": 15}, 100),
        ({}, 0),
    ],
)
def test_debt_is_not_counted_twice(rows: dict[str, float], debt: float) -> None:
    filed = company(*(balance(tag, value) for tag, value in rows.items()), balance("Assets", 1))
    assert total_debt(filed, date(2025, 3, 1)) == debt


@pytest.mark.parametrize(
    ("debt", "interest", "known"),
    [(100, 5, True), (0, 0.1, True), (0, None, True), (0, 5, False), (20, 5, False)],
)
def test_debt_that_cannot_explain_the_interest_is_unknown(
    debt: float, interest: float | None, known: bool
) -> None:
    assert debt_is_known(debt, interest, assets=500) is known


def test_financials_use_only_what_was_filed(tmp_path: Path) -> None:
    def annual(tag: str, year_: int, value: float) -> Row:
        return (tag, "USD", f"{year_}-01-01", f"{year_}-12-31", value, f"{year_ + 1}-02-01")

    rows = [
        annual(tag, y, value * (1 + 0.1 * (y - 2022)))
        for y in (2022, 2023, 2024)
        for tag, value in {
            "Revenues": 1000,
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxes"
            "ExtraordinaryItemsNoncontrollingInterest": 90,
            "InterestExpense": 10,
            "Depreciation": 30,
            "AmortizationOfIntangibleAssets": 20,
            "GoodwillImpairmentLoss": 15,
            "RestructuringSettlementAndImpairmentProvisions": 40,
        }.items()
    ]
    shares = "EntityCommonStockSharesOutstanding"
    rows += [(shares, "shares", None, f"{y}-01-20", 50.0, f"{y}-02-01") for y in (2023, 2024, 2025)]
    frame = pd.DataFrame(rows, columns=["tag", "unit", "start", "end", "value", "filed"])
    for column in ("start", "end", "filed"):
        frame[column] = pd.to_datetime(frame[column]).astype("datetime64[s]")
    frame["taxonomy"], frame["accession"], frame["form"] = "us-gaap", "x", "10-K"
    cache = Cache(tmp_path)
    cache.write_companies({"AAA": 1})
    cache.write_facts(1, frame.astype({"value": float}))
    cache.write_prices("AAA", price_frame([10.0, 11.0], "2025-03-03"))

    before = load_financials(cache, "AAA", date(2024, 6, 1))
    assert [y.end.year for y in before.years] == [2022, 2023]
    assert before.latest.revenue == pytest.approx(1100)
    now = load_financials(cache, "AAA", date(2025, 3, 4))
    assert now.latest.revenue == pytest.approx(1200)
    # Neither operating income nor total depreciation is reported, but both follow from the rest.
    assert now.latest.operating_income == pytest.approx(120)
    assert now.latest.depreciation == pytest.approx(60)
    # The combined figure has the impairment in it, which mustn't count twice.
    assert now.latest.impairments == pytest.approx(18)
    assert now.latest.restructuring == pytest.approx(48 - 18)
    assert now.growth() == pytest.approx((1200 / 1000) ** 0.5 - 1)


# Earnings quality


def statuses(
    *years: Year, filings: tuple[Filing, ...] = (), finance: bool = False
) -> dict[str, str]:
    checks = check_quality(years, filings, date(2026, 3, 1), finance)
    return {check.name: check.status for check in checks}


def test_healthy_and_unhealthy_earnings() -> None:
    def history(cash: float, stock: float, charge: float) -> list[Year]:
        return [
            year(
                y,
                revenue=1000.0,
                net_income=100.0,
                operating_cash_flow=cash,
                total_assets=800.0,
                receivables=100.0 + (stock if y == 2025 else 0.0),
                inventory=100.0 + (stock if y == 2025 else 0.0),
                restructuring=charge,
                stock_compensation=20.0,
            )
            for y in (2023, 2024, 2025)
        ]

    assert set(statuses(*history(130.0, 0.0, 0.0)).values()) == {"ok"}
    bad = statuses(*history(50.0, 30.0, 10.0))
    flagged = {name for name, status in bad.items() if status == "flag"}
    assert flagged == set(bad) - {"Restatements and auditor changes"}


def test_missing_figures_are_unknown_rather_than_fine() -> None:
    result = statuses(year(2024), year(2025))
    assert result["Accruals"] == result["Cash conversion"] == result["Inventory"] == "unknown"


def test_withdrawn_accounts_are_flagged_for_two_years() -> None:
    def event(day: date) -> Filing:
        return Filing(1, "a", "8-K", day, None, "4.02,9.01", "a.htm")

    name = "Restatements and auditor changes"
    assert statuses(filings=(event(date(2025, 1, 5)),), finance=True) == {name: "flag"}
    assert statuses(filings=(event(date(2022, 1, 5)),), finance=True) == {name: "ok"}
