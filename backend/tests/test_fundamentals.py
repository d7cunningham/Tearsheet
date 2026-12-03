"""Point-in-time fundamentals."""

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from tearsheet.data.errors import DataError
from tearsheet.data.fundamentals import Fundamentals

Row = tuple[str, str, str | None, str, float, str]


def company(*rows: Row) -> Fundamentals:
    """Build a company from (tag, unit, start, end, value, filed) rows."""
    frame = pd.DataFrame(rows, columns=["tag", "unit", "start", "end", "value", "filed"])
    for column in ("start", "end", "filed"):
        frame[column] = pd.to_datetime(frame[column])
    return Fundamentals(frame.astype({"value": float}))


def income(start: str, end: str, value: float, filed: str) -> Row:
    return ("NetIncomeLoss", "USD", start, end, value, filed)


# A calendar-year company: 2022 and 2023 annual reports, and first-half results in between.
HISTORY = (
    income("2022-01-01", "2022-12-31", 100, "2023-02-15"),
    income("2022-01-01", "2022-06-30", 40, "2022-08-01"),
    income("2023-01-01", "2023-06-30", 55, "2023-08-01"),
    income("2022-01-01", "2022-06-30", 40, "2023-08-01"),
    income("2023-04-01", "2023-06-30", 30, "2023-08-01"),
    income("2023-01-01", "2023-12-31", 130, "2024-02-15"),
)


def value(source: Fundamentals, item: str, as_of: str) -> float | None:
    found = source.latest(item, date.fromisoformat(as_of))
    return found.value if found else None


def test_a_report_is_usable_the_day_after_it_is_filed() -> None:
    source = company(*HISTORY)
    assert value(source, "net_income", "2023-02-15") is None
    assert value(source, "net_income", "2023-02-16") == 100


def test_trailing_year_combines_annual_and_year_to_date() -> None:
    source = company(*HISTORY)
    assert value(source, "net_income", "2023-08-01") == 100
    assert value(source, "net_income", "2023-08-02") == 100 + 55 - 40
    assert value(source, "net_income", "2024-02-16") == 130


def test_restatement_is_unknown_until_filed() -> None:
    restated = income("2022-01-01", "2022-12-31", 80, "2023-05-01")
    source = company(*HISTORY[:1], restated)
    assert value(source, "net_income", "2023-05-01") == 100
    assert value(source, "net_income", "2023-05-02") == 80


def test_balance_sheet_uses_the_latest_date() -> None:
    source = company(
        ("Assets", "USD", None, "2022-12-31", 500, "2023-02-15"),
        ("Assets", "USD", None, "2023-03-31", 520, "2023-05-01"),
        ("Assets", "USD", None, "2022-12-31", 500, "2023-05-01"),
    )
    assert value(source, "total_assets", "2023-04-30") == 500
    assert value(source, "total_assets", "2023-05-02") == 520


def test_tag_changes_are_followed() -> None:
    contract = "RevenueFromContractWithCustomerExcludingAssessedTax"
    source = company(
        ("SalesRevenueNet", "USD", "2017-01-01", "2017-12-31", 10, "2018-02-15"),
        (contract, "USD", "2018-01-01", "2018-12-31", 12, "2019-02-15"),
    )
    assert value(source, "revenue", "2018-06-01") == 10
    assert value(source, "revenue", "2019-03-01") == 12
    assert [v.value for v in source.annual("revenue", date(2019, 3, 1))] == [10, 12]


def test_old_values_expire() -> None:
    source = company(*HISTORY[:1])
    assert value(source, "net_income", "2024-03-01") == 100
    assert value(source, "net_income", "2024-06-01") is None


def test_other_units_are_ignored() -> None:
    source = company(("NetIncomeLoss", "EUR", "2022-01-01", "2022-12-31", 100, "2023-02-15"))
    assert value(source, "net_income", "2023-03-01") is None


def test_unknown_item() -> None:
    with pytest.raises(DataError, match="Unknown item"):
        company(*HISTORY).latest("profit", date(2024, 1, 1))


SPLITS = [(date(2023, 6, 1), 4.0)]


def shares(
    as_of: str, *counts: tuple[str, str, float, str], splits: list[tuple[date, float]] = SPLITS
) -> float | None:
    """Look up shares from (tag, period end, count, filed) rows."""
    source = company(*((tag, "shares", None, end, n, filed) for tag, end, n, filed in counts))
    found = source.shares_outstanding(date.fromisoformat(as_of), splits)
    return found.value if found else None


COVER = "EntityCommonStockSharesOutstanding"
BALANCE = "CommonStockSharesOutstanding"


def test_shares_are_scaled_by_splits_after_filing() -> None:
    count = (COVER, "2023-04-20", 100.0, "2023-05-01")
    assert shares("2023-05-31", count) == 100
    assert shares("2023-06-01", count) == 400


def test_shares_filed_after_a_split_already_reflect_it() -> None:
    """Netflix's July 2015 report gave a post-split count dated before the split."""
    assert shares("2023-07-02", (COVER, "2023-05-31", 400.0, "2023-07-01")) == 400


def test_spin_offs_do_not_change_the_share_count() -> None:
    """Yahoo records Abbott's spin-off of AbbVie as a 2.0842-for-1 split."""
    count = (COVER, "2012-09-30", 100.0, "2012-11-07")
    assert shares("2013-01-03", count, splits=[(date(2013, 1, 2), 2.084201750729471)]) == 100
    assert shares("2013-01-03", count, splits=[(date(2013, 1, 2), 1.5)]) == 150


def test_mistyped_share_counts_are_ignored() -> None:
    previous = (COVER, "2023-01-20", 98.0, "2023-02-01")
    typo = (COVER, "2023-04-20", 100e6, "2023-05-01")
    balance = (BALANCE, "2023-03-31", 101.0, "2023-05-01")
    assert shares("2023-05-02", previous, typo, balance) == 101
    assert shares("2023-05-02", previous, typo) is None  # No way to tell which is right.
    # A merger that adds half as many shares again is believed.
    assert shares("2023-05-02", previous, (COVER, "2023-04-20", 150.0, "2023-05-01")) == 150


def test_daily_series_matches_individual_lookups() -> None:
    source = company(
        *HISTORY,
        ("EntityCommonStockSharesOutstanding", "shares", None, "2023-04-20", 100, "2023-05-01"),
    )
    days = [date(2022, 6, 1) + timedelta(days=i) for i in range(1300)]

    def expected(item: str, day: date) -> float:
        if item == "shares_outstanding":
            found = source.shares_outstanding(day, SPLITS)
        else:
            found = source.latest(item, day)
        return found.value if found else np.nan

    for item in ("net_income", "shares_outstanding"):
        np.testing.assert_array_equal(
            source.daily(item, days, SPLITS), [expected(item, day) for day in days]
        )


def test_52_and_53_week_years_match() -> None:
    """Apple-style fiscal years end on a Saturday, so period lengths vary by a week."""
    source = company(
        income("2022-09-25", "2023-09-30", 100, "2023-11-03"),  # 53 weeks
        income("2022-09-25", "2022-12-31", 30, "2023-02-03"),  # 14 weeks
        income("2023-10-01", "2023-12-30", 34, "2024-02-02"),  # 13 weeks
    )
    assert value(source, "net_income", "2024-02-03") == 104


def test_trailing_year_falls_back_when_the_prior_period_is_missing() -> None:
    source = company(HISTORY[0], HISTORY[2])
    assert value(source, "net_income", "2023-08-02") == 100


def test_no_trailing_year_without_an_annual_report() -> None:
    assert value(company(HISTORY[1]), "net_income", "2022-09-01") is None


def test_total_revenue_is_preferred_over_contract_revenue() -> None:
    contract = "RevenueFromContractWithCustomerExcludingAssessedTax"
    source = company(
        (contract, "USD", "2022-01-01", "2022-12-31", 90, "2023-02-15"),
        ("Revenues", "USD", "2022-01-01", "2022-12-31", 100, "2023-02-15"),
    )
    assert value(source, "revenue", "2023-03-01") == 100


def test_sales_of_a_joint_venture_are_not_the_total() -> None:
    contract = "RevenueFromContractWithCustomerExcludingAssessedTax"
    taxed = "RevenueFromContractWithCustomerIncludingAssessedTax"
    year = ("USD", "2023-01-01", "2023-12-31")
    source = company(
        ("Revenues", *year, 20, "2024-02-15"),
        (contract, *year, 190, "2024-02-15"),
        (taxed, *year, 500, "2024-02-15"),  # Taxes can be most of it.
        ("Revenues", *year, 80, "2025-02-15"),  # Restated after a sale of a division.
    )
    assert value(source, "revenue", "2024-03-01") == 190
    assert [v.value for v in source.annual("revenue", date(2024, 3, 1))] == [190]
    assert value(source, "revenue", "2025-03-01") == 80


def test_annual_history_changes_as_reports_arrive() -> None:
    source = company(*HISTORY, income("2022-01-01", "2022-12-31", 95, "2024-02-15"))
    assert [v.value for v in source.annual("net_income", date(2023, 6, 1))] == [100]
    assert [v.value for v in source.annual("net_income", date(2024, 6, 1))] == [95, 130]


def test_annual_balances_use_fiscal_year_ends() -> None:
    source = company(
        *HISTORY,
        ("Assets", "USD", None, "2022-12-31", 500, "2023-02-15"),
        ("Assets", "USD", None, "2023-06-30", 520, "2023-08-01"),
        ("Assets", "USD", None, "2023-12-31", 540, "2024-02-15"),
    )
    assert [v.value for v in source.annual("total_assets", date(2024, 6, 1))] == [500, 540]


def test_diluted_shares_are_the_last_resort() -> None:
    tag = "WeightedAverageNumberOfDilutedSharesOutstanding"
    source = company(
        (tag, "shares", "2022-01-01", "2022-12-31", 90, "2023-02-15"),
        (tag, "shares", "2022-10-01", "2022-12-31", 95, "2023-02-15"),
    )
    found = source.shares_outstanding(date(2023, 3, 1), [])
    assert found is not None
    assert found.value == 95  # The quarter is more recent than the full-year average.
    assert company(*HISTORY).shares_outstanding(date(2024, 3, 1), []) is None


def test_future_filings_never_change_a_past_answer() -> None:
    full = company(*HISTORY)
    for cutoff in ("2023-03-01", "2023-08-01", "2023-12-01"):
        known = company(*(row for row in HISTORY if row[5] < cutoff))
        assert value(full, "net_income", cutoff) == value(known, "net_income", cutoff)
