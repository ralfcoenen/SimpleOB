from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from types import MappingProxyType

from simpleob.accounting.financial_statement_position import (
    FinancialStatementPosition,
)
from simpleob.domain.money import ZERO
from simpleob.domain.balance_sheet_account_contribution import (
    BalanceSheetAccountContribution,
)
from simpleob.domain.balance_sheet_presentation_contribution import (
    BalanceSheetPresentationContribution,
)


@dataclass(frozen=True, slots=True)
class BalanceSheet:
    assets: FinancialStatementPosition
    liabilities: FinancialStatementPosition
    amounts: Mapping[FinancialStatementPosition, Decimal]
    uncovered_equity_deficit_applied: bool = False
    account_contributions: tuple[BalanceSheetAccountContribution, ...] = ()
    presentation_contributions: tuple[
        BalanceSheetPresentationContribution,
        ...
    ] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.uncovered_equity_deficit_applied, bool):
            raise TypeError(
                "uncovered_equity_deficit_applied muss bool sein."
            )
        if not isinstance(self.account_contributions, tuple):
            raise TypeError("account_contributions muss ein Tupel sein.")
        if not all(
            isinstance(item, BalanceSheetAccountContribution)
            for item in self.account_contributions
        ):
            raise TypeError(
                "account_contributions darf nur BalanceSheetAccountContribution "
                "enthalten."
            )
        if not isinstance(self.presentation_contributions, tuple):
            raise TypeError("presentation_contributions muss ein Tupel sein.")
        if not all(
            isinstance(item, BalanceSheetPresentationContribution)
            for item in self.presentation_contributions
        ):
            raise TypeError(
                "presentation_contributions darf nur "
                "BalanceSheetPresentationContribution enthalten."
            )
        object.__setattr__(
            self,
            "amounts",
            MappingProxyType(dict(self.amounts)),
        )

    def amount_for(
        self,
        position: FinancialStatementPosition,
    ) -> Decimal:
        return self.amounts.get(position, ZERO)

    def is_balanced(self) -> bool:
        return (
            self.amount_for(self.assets)
            == self.amount_for(self.liabilities)
        )

    def has_nonzero_amount_in_subtree(
        self,
        position: FinancialStatementPosition,
    ) -> bool:
        """Prüft, ob diese Position oder ein Kind einen Betrag trägt."""

        if self.amount_for(position) != ZERO:
            return True

        return any(
            self.has_nonzero_amount_in_subtree(child)
            for child in position.children
        )
