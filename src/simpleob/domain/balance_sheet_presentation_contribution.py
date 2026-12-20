"""Rechnerischer Beitrag einer Bilanz-Ausweistransformation."""

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from simpleob.accounting.financial_statement_position import (
    FinancialStatementPosition,
)


class BalanceSheetPresentationContributionKind(str, Enum):
    """Herkunft eines rechnerischen Bilanzbeitrags."""

    NET_INCOME = "net_income"
    UNCOVERED_EQUITY_DEFICIT = "uncovered_equity_deficit"
    PROFIT_APPROPRIATION = "profit_appropriation"


@dataclass(frozen=True, slots=True)
class BalanceSheetPresentationContribution:
    """Ein rechnerischer, kontenloser Beitrag zu einer Bilanzposition."""

    position: FinancialStatementPosition
    description: str
    amount: Decimal
    kind: BalanceSheetPresentationContributionKind

    def __post_init__(self) -> None:
        if not isinstance(self.position, FinancialStatementPosition):
            raise TypeError("position muss eine FinancialStatementPosition sein.")
        if not isinstance(self.description, str):
            raise TypeError("description muss eine Zeichenkette sein.")
        if not self.description.strip():
            raise ValueError("description darf nicht leer sein.")
        if not isinstance(self.amount, Decimal):
            raise TypeError("amount muss ein Decimal sein.")
        if not isinstance(
            self.kind,
            BalanceSheetPresentationContributionKind,
        ):
            raise TypeError(
                "kind muss ein BalanceSheetPresentationContributionKind sein."
            )

        object.__setattr__(self, "description", self.description.strip())
