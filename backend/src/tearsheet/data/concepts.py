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


# Includes taxes that are passed on, which can be most of it, as with tobacco.
SALES_WITH_TAXES = "RevenueFromContractWithCustomerIncludingAssessedTax"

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
            SALES_WITH_TAXES,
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
    "pretax_income": Concept(
        "flow",
        (
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
        ),
    ),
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
        (
            "PaymentsToAcquirePropertyPlantAndEquipment",
            "PaymentsToAcquireProductiveAssets",
            "PaymentsForCapitalImprovements",
            "PaymentsToAcquireOilAndGasPropertyAndEquipment",
            "PaymentsToExploreAndDevelopOilAndGasProperties",
            "PaymentsForProceedsFromProductiveAssets",
            "PaymentsToAcquireOtherPropertyPlantAndEquipment",
            "PaymentsToAcquireOtherProductiveAssets",
        ),
    ),
    "depreciation_and_amortization": Concept(
        "flow",
        (
            "DepreciationDepletionAndAmortization",
            "DepreciationAmortizationAndAccretionNet",
            "DepreciationAndAmortization",
        ),
    ),
    # Many companies only report these two separately.
    "depreciation": Concept("flow", ("Depreciation",)),
    "amortization_of_intangibles": Concept("flow", ("AmortizationOfIntangibleAssets",)),
    "stock_compensation": Concept("flow", ("ShareBasedCompensation",)),
    "restructuring": Concept("flow", ("RestructuringCharges",)),
    "restructuring_and_impairments": Concept(
        "flow", ("RestructuringSettlementAndImpairmentProvisions",)
    ),
    "impairments": Concept(
        "flow", ("AssetImpairmentCharges", "GoodwillImpairmentLoss", "ImpairmentOfRealEstate")
    ),
    "dividends_paid": Concept("flow", ("PaymentsOfDividends", "PaymentsOfDividendsCommonStock")),
    "buybacks": Concept("flow", ("PaymentsForRepurchaseOfCommonStock",)),
    "acquisitions": Concept(
        "flow",
        (
            "PaymentsToAcquireBusinessesNetOfCashAcquired",
            "PaymentsToAcquireBusinessesAndInterestInAffiliates",
        ),
    ),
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
    # The same debt, split the way each company reports it. See `research.financials.total_debt`.
    "debt_noncurrent": Concept(
        "instant", ("LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations")
    ),
    "debt_long_term_total": Concept("instant", ("LongTermDebt",)),
    "debt_long_term_current": Concept(
        "instant", ("LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent")
    ),
    "debt_current_total": Concept("instant", ("DebtCurrent",)),
    # Some companies only have notes, or only one total for everything.
    "notes_noncurrent": Concept(
        "instant",
        (
            "LongTermNotesPayable",
            "LongTermNotesAndLoans",
            "ConvertibleLongTermNotesPayable",
            "ConvertibleDebtNoncurrent",
            "SeniorLongTermNotes",
        ),
    ),
    "notes_current": Concept(
        "instant",
        (
            "NotesPayableCurrent",
            "ConvertibleNotesPayableCurrent",
            "ConvertibleDebtCurrent",
            "SeniorNotesCurrent",
        ),
    ),
    "debt_combined": Concept(
        "instant", ("DebtLongtermAndShorttermCombinedAmount", "DebtAndCapitalLeaseObligations")
    ),
    "short_term_borrowings": Concept("instant", ("ShortTermBorrowings", "CommercialPaper")),
    "short_term_investments": Concept(
        "instant",
        (
            "MarketableSecuritiesCurrent",
            "ShortTermInvestments",
            "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
        ),
    ),
    "long_term_securities": Concept(
        "instant",
        ("MarketableSecuritiesNoncurrent", "AvailableForSaleSecuritiesDebtSecuritiesNoncurrent"),
    ),
    "minority_interest": Concept("instant", ("MinorityInterest",)),
    "preferred_stock": Concept("instant", ("PreferredStockValue",)),
    "property": Concept(
        "instant",
        (
            "PropertyPlantAndEquipmentNet",
            "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAsset"
            "AfterAccumulatedDepreciationAndAmortization",
        ),
    ),
}

# Share counts need special handling; see `Fundamentals.shares_outstanding`.
COVER_PAGE_SHARES = "EntityCommonStockSharesOutstanding"
BALANCE_SHEET_SHARES = "CommonStockSharesOutstanding"
DILUTED_SHARES = "WeightedAverageNumberOfDilutedSharesOutstanding"
SHARE_TAGS = (COVER_PAGE_SHARES, BALANCE_SHEET_SHARES, DILUTED_SHARES)

ALL_TAGS = tuple({tag for concept in CONCEPTS.values() for tag in concept.tags} | set(SHARE_TAGS))
