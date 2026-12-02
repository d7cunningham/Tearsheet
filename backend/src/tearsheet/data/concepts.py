"""Mapping from plain financial items to the XBRL tags companies use for them.

Companies choose among several tags for the same thing and switch between them over time.
Each item lists its tags in order of preference.
"""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Concept:
    """One financial item.

    `flow` items cover a period, such as revenue. `instant` items are measured on a date,
    such as total assets.
    """

    kind: Literal["flow", "instant"]
    tags: tuple[str, ...]
    unit: str = "USD"


CONCEPTS: dict[str, Concept] = {
    # Income statement
    "revenue": Concept(
        "flow",
        (
            "Revenues",
            "RevenuesNetOfInterestExpense",  # Banks
            "RegulatedAndUnregulatedOperatingRevenue",  # Utilities
            "RealEstateRevenueNet",
            "RevenuesExcludingInterestAndDividends",
            # These can leave out leases, interest and other income, so totals come first.
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            "RevenueFromContractWithCustomerIncludingAssessedTax",
            "SalesRevenueNet",
            "SalesRevenueGoodsNet",
        ),
    ),
    "cost_of_revenue": Concept(
        "flow", ("CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold")
    ),
    "gross_profit": Concept("flow", ("GrossProfit",)),
    "operating_income": Concept("flow", ("OperatingIncomeLoss",)),
    "net_income": Concept(
        "flow", ("NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss")
    ),
    "research_and_development": Concept("flow", ("ResearchAndDevelopmentExpense",)),
    "interest_expense": Concept("flow", ("InterestExpense", "InterestExpenseNonoperating")),
    "income_tax": Concept("flow", ("IncomeTaxExpenseBenefit",)),
    # Cash flow statement
    "operating_cash_flow": Concept(
        "flow",
        (
            "NetCashProvidedByUsedInOperatingActivities",
            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
        ),
    ),
    "capex": Concept(
        "flow",
        ("PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"),
    ),
    "depreciation_and_amortization": Concept(
        "flow",
        (
            "DepreciationDepletionAndAmortization",
            "DepreciationAmortizationAndAccretionNet",
            "DepreciationAndAmortization",
        ),
    ),
    "stock_compensation": Concept("flow", ("ShareBasedCompensation",)),
    "dividends_paid": Concept("flow", ("PaymentsOfDividends", "PaymentsOfDividendsCommonStock")),
    "buybacks": Concept("flow", ("PaymentsForRepurchaseOfCommonStock",)),
    # Balance sheet
    "total_assets": Concept("instant", ("Assets",)),
    "total_liabilities": Concept("instant", ("Liabilities",)),
    "equity": Concept(
        "instant",
        (
            "StockholdersEquity",
            "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
        ),
    ),
    "cash": Concept(
        "instant",
        (
            "CashAndCashEquivalentsAtCarryingValue",
            "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        ),
    ),
    "current_assets": Concept("instant", ("AssetsCurrent",)),
    "current_liabilities": Concept("instant", ("LiabilitiesCurrent",)),
    "inventory": Concept("instant", ("InventoryNet",)),
    "receivables": Concept("instant", ("AccountsReceivableNetCurrent", "ReceivablesNetCurrent")),
    "long_term_debt": Concept("instant", ("LongTermDebtNoncurrent", "LongTermDebt")),
    "current_debt": Concept("instant", ("LongTermDebtCurrent", "DebtCurrent")),
}

# Share counts need special handling; see `Fundamentals.shares_outstanding`.
COVER_PAGE_SHARES = "EntityCommonStockSharesOutstanding"
BALANCE_SHEET_SHARES = "CommonStockSharesOutstanding"
DILUTED_SHARES = "WeightedAverageNumberOfDilutedSharesOutstanding"
SHARE_TAGS = (COVER_PAGE_SHARES, BALANCE_SHEET_SHARES, DILUTED_SHARES)

ALL_TAGS = tuple({tag for concept in CONCEPTS.values() for tag in concept.tags} | set(SHARE_TAGS))
