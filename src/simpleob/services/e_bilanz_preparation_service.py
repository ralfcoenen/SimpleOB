"""Aufbereitung der HGB-Abschlusswerte für die E-Bilanz."""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

from simpleob.accounting.balance_sheet import BalanceSheet
from simpleob.accounting.financial_statement_builder import (
    FinancialStatementBuilder,
)
from simpleob.accounting.financial_statement_position import (
    FinancialStatementPosition,
)
from simpleob.accounting.income_statement import IncomeStatement
from simpleob.accounting.ledger import Ledger
from simpleob.domain.account_type import AccountType
from simpleob.domain.balance_sheet_account_contribution import (
    BalanceSheetAccountContribution,
)
from simpleob.domain.balance_sheet_presentation import (
    BalanceSheetPresentation,
)
from simpleob.domain.balance_sheet_presentation_contribution import (
    BalanceSheetPresentationContribution,
)
from simpleob.domain.money import ZERO
from simpleob.services.closing_result import ClosingResult
from simpleob.services.closing_service import ClosingService


@dataclass(frozen=True, slots=True)
class EBilanzPreparationResult:
    """Enthält die aufbereiteten HGB-Werte für die E-Bilanz."""

    income_statement: IncomeStatement
    balance_sheet: BalanceSheet
    net_income: Decimal

    amounts: dict[
        FinancialStatementPosition,
        Decimal,
    ]

    balance_sheet_amounts: dict[
        FinancialStatementPosition,
        Decimal,
    ]

    income_statement_amounts: dict[
        FinancialStatementPosition,
        Decimal,
    ]
    balance_sheet_presentation: BalanceSheetPresentation = (
        BalanceSheetPresentation.BEFORE_APPROPRIATION
    )


class EBilanzPreparationService:
    """Bereitet GuV und Schlussbilanz für die E-Bilanz auf."""

    def __init__(
        self,
        *,
        statement_builder: FinancialStatementBuilder,
        closing_service: ClosingService,
        account_types: Mapping[str, AccountType],
        assets: FinancialStatementPosition,
        liabilities: FinancialStatementPosition,
        income_summary_account_number: str,
    ) -> None:
        self._statement_builder = statement_builder
        self._closing_service = closing_service
        self._account_types = account_types
        self._assets = assets
        self._liabilities = liabilities
        self._income_summary_account_number = (
            income_summary_account_number
        )

    def update_accounting_context(
        self,
        *,
        statement_builder: FinancialStatementBuilder,
        closing_service: ClosingService,
        account_types: Mapping[str, AccountType],
        income_summary_account_number: str,
    ) -> None:
        """Übernimmt die aktuellen Kontenrahmenabhängigkeiten."""

        self._statement_builder = statement_builder
        self._closing_service = closing_service
        self._account_types = account_types
        self._income_summary_account_number = income_summary_account_number

    def prepare(
        self,
        *,
        income_statement: IncomeStatement,
        closed_ledger: Ledger,
    ) -> EBilanzPreparationResult:
        """Verbindet GuV vor Abschluss mit Bilanz nach Abschluss."""

        balance_sheet_account_types = (
            AccountType.ASSET,
            AccountType.LIABILITY,
            AccountType.EQUITY,
        )

        balance_sheet_balances = tuple(
            balance
            for balance in closed_ledger.balances()
            if (
                self._account_types.get(
                    balance.account_number
                )
                in balance_sheet_account_types
                and (
                    balance.debit_balance > ZERO
                    or balance.credit_balance > ZERO
                )
                and (
                    balance.account_number
                    != self._income_summary_account_number
                )
            )
        )

        net_income = self._closing_service.calculate_net_income(
            income_statement=income_statement,
        )

        closing_result = ClosingResult(
            net_income=net_income,
        )

        equity = next(
            position
            for position in self._liabilities.children
            if position.code == "HGB.266.PASSIVA.A"
        )

        result_position = next(
            position
            for position in equity.children
            if position.code == "HGB.266.PASSIVA.A.V"
        )

        balance_sheet_account_contributions: list[
            BalanceSheetAccountContribution
        ] = []
        balance_sheet_presentation_contributions: list[
            BalanceSheetPresentationContribution
        ] = []

        balance_sheet_amounts = (
            self._statement_builder.build(
                balances=balance_sheet_balances,
                root_positions=(
                    self._assets,
                    self._liabilities,
                ),
                closing_result=closing_result,
                result_position=result_position,
                account_contributions=balance_sheet_account_contributions,
                presentation_contributions=(
                    balance_sheet_presentation_contributions
                ),
            )
        )

        balance_sheet = BalanceSheet(
            assets=self._assets,
            liabilities=self._liabilities,
            amounts=balance_sheet_amounts,
            account_contributions=tuple(balance_sheet_account_contributions),
            presentation_contributions=tuple(
                balance_sheet_presentation_contributions
            ),
        )

        income_statement_amounts = dict(
            income_statement.amounts
        )

        amounts = {
            **income_statement_amounts,
            **balance_sheet_amounts,
        }

        return EBilanzPreparationResult(
            income_statement=income_statement,
            balance_sheet=balance_sheet,
            net_income=net_income,
            amounts=amounts,
            balance_sheet_amounts=balance_sheet_amounts,
            income_statement_amounts=(
                income_statement_amounts
            ),
        )
