"""PySide6-Darstellung der Bilanz."""

from decimal import Decimal

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from simpleob.accounting.balance_sheet import BalanceSheet
from simpleob.accounting.financial_statement_position import (
    FinancialStatementPosition,
)
from simpleob.domain.balance_sheet_account_contribution import (
    BalanceSheetAccountContribution,
)
from simpleob.domain.balance_sheet_presentation_contribution import (
    BalanceSheetPresentationContribution,
)
from simpleob.domain.money import ZERO


class BalanceSheetFrame(QWidget):
    """Stellt eine HGB-Bilanz dar."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        self._show_contribution_details: bool | None = None
        self._create_ui()

    def _create_ui(self) -> None:
        """Erzeugt die Bilanzdarstellung."""

        layout = QVBoxLayout(self)

        headings_layout = QHBoxLayout()

        assets_label = QLabel("Aktiva")
        assets_label.setStyleSheet(
            "font-size: 15px; font-weight: bold;"
        )
        headings_layout.addWidget(assets_label)

        liabilities_label = QLabel("Passiva")
        liabilities_label.setStyleSheet(
            "font-size: 15px; font-weight: bold;"
        )
        headings_layout.addWidget(liabilities_label)

        layout.addLayout(headings_layout)

        controls_layout = QHBoxLayout()
        self._expand_all_button = QPushButton("Alle aufklappen")
        self._expand_all_button.clicked.connect(self._expand_all)
        controls_layout.addWidget(self._expand_all_button)
        self._collapse_all_button = QPushButton("Alle zuklappen")
        self._collapse_all_button.clicked.connect(self._collapse_all)
        controls_layout.addWidget(self._collapse_all_button)
        layout.addLayout(controls_layout)

        trees_layout = QHBoxLayout()

        self._assets_tree = self._create_tree()
        self._liabilities_tree = self._create_tree()

        trees_layout.addWidget(self._assets_tree)
        trees_layout.addWidget(self._liabilities_tree)

        layout.addLayout(trees_layout)

        self._totals_label = QLabel(
            "Aktiva: 0,00 €   Passiva: 0,00 €"
        )
        self._totals_label.setStyleSheet(
            "font-size: 12px; font-weight: bold;"
        )
        self._totals_label.setAlignment(
            self._totals_label.alignment()
        )
        layout.addWidget(self._totals_label)

        self._status_label = QLabel(
            "Bilanz ausgeglichen: Ja"
        )
        layout.addWidget(self._status_label)

    @staticmethod
    def _create_tree() -> QTreeWidget:
        """Erzeugt eine Baumansicht für eine Bilanzseite."""

        tree = QTreeWidget()
        tree.setColumnCount(2)
        tree.setHeaderLabels(
            (
                "Position",
                "Betrag",
            )
        )
        tree.setColumnWidth(0, 330)
        tree.setColumnWidth(1, 130)
        tree.setAlternatingRowColors(True)

        return tree

    def update_balance_sheet(
        self,
        balance_sheet: BalanceSheet,
    ) -> None:
        """Zeigt die übergebene Bilanz an."""

        expanded_assets = self._expanded_position_codes(self._assets_tree)
        expanded_liabilities = self._expanded_position_codes(
            self._liabilities_tree
        )
        had_previous_tree = (
            self._assets_tree.topLevelItemCount() > 0
            or self._liabilities_tree.topLevelItemCount() > 0
        )
        self._assets_tree.clear()
        self._liabilities_tree.clear()

        account_contributions_by_code: dict[
            str, list[BalanceSheetAccountContribution]
        ] = {}
        for contribution in balance_sheet.account_contributions:
            account_contributions_by_code.setdefault(
                contribution.position.code, []
            ).append(contribution)
        presentation_contributions_by_code: dict[
            str, list[BalanceSheetPresentationContribution]
        ] = {}
        for contribution in balance_sheet.presentation_contributions:
            presentation_contributions_by_code.setdefault(
                contribution.position.code, []
            ).append(contribution)

        self._insert_position(
            tree=self._assets_tree,
            parent=None,
            position=balance_sheet.assets,
            balance_sheet=balance_sheet,
            account_contributions_by_code=account_contributions_by_code,
            presentation_contributions_by_code=(
                presentation_contributions_by_code
            ),
        )

        self._insert_position(
            tree=self._liabilities_tree,
            parent=None,
            position=balance_sheet.liabilities,
            balance_sheet=balance_sheet,
            account_contributions_by_code=account_contributions_by_code,
            presentation_contributions_by_code=(
                presentation_contributions_by_code
            ),
        )

        if had_previous_tree:
            if self._show_contribution_details is None:
                self._restore_expanded_position_codes(
                    self._assets_tree, expanded_assets
                )
                self._restore_expanded_position_codes(
                    self._liabilities_tree, expanded_liabilities
                )
            else:
                self._set_contribution_details_visible(
                    self._show_contribution_details
                )
        else:
            self._assets_tree.expandToDepth(1)
            self._liabilities_tree.expandToDepth(1)

        assets_total = balance_sheet.amount_for(
            balance_sheet.assets
        )
        liabilities_total = balance_sheet.amount_for(
            balance_sheet.liabilities
        )

        self._totals_label.setText(
            "Aktiva: "
            f"{self._format_amount(assets_total)} €"
            "   "
            "Passiva: "
            f"{self._format_amount(liabilities_total)} €"
        )

        if balance_sheet.is_balanced():
            self._status_label.setText(
                "Bilanz ausgeglichen: Ja"
            )
        else:
            difference = (
                assets_total
                - liabilities_total
            )

            self._status_label.setText(
                "Bilanz ausgeglichen: Nein"
                "   Differenz: "
                f"{self._format_amount(difference)} €"
            )

    def _insert_position(
        self,
        *,
        tree: QTreeWidget,
        parent: QTreeWidgetItem | None,
        position: FinancialStatementPosition,
        balance_sheet: BalanceSheet,
        account_contributions_by_code: dict[
            str, list[BalanceSheetAccountContribution]
        ],
        presentation_contributions_by_code: dict[
            str, list[BalanceSheetPresentationContribution]
        ],
    ) -> None:
        """Fügt eine HGB-Position rekursiv ein."""

        amount = balance_sheet.amount_for(
            position
        )

        if (
            not balance_sheet.has_nonzero_amount_in_subtree(position)
            and not self._has_contributions_in_subtree(
                position,
                account_contributions_by_code,
                presentation_contributions_by_code,
            )
        ):
            return

        item = QTreeWidgetItem(
            (
                position.name,
                self._format_amount(amount),
            )
        )
        item.setData(0, Qt.ItemDataRole.UserRole, position.code)

        if parent is None:
            tree.addTopLevelItem(item)
        else:
            parent.addChild(item)

        for child in position.children:
            self._insert_position(
                tree=tree,
                parent=item,
                position=child,
                balance_sheet=balance_sheet,
                account_contributions_by_code=account_contributions_by_code,
                presentation_contributions_by_code=(
                    presentation_contributions_by_code
                ),
            )

        for contribution in sorted(
            account_contributions_by_code.get(position.code, ()),
            key=lambda item: item.account_number,
        ):
            if contribution.amount == Decimal("0"):
                continue
            self._insert_detail(
                item,
                f"{contribution.account_number} {contribution.account_description}",
                contribution.amount,
            )

        for contribution in presentation_contributions_by_code.get(
            position.code, ()
        ):
            if contribution.amount == Decimal("0"):
                continue
            self._insert_detail(
                item,
                f"[Rechnerisch] {contribution.description}",
                contribution.amount,
            )

    def _insert_detail(
        self,
        parent: QTreeWidgetItem,
        label: str,
        amount: Decimal,
    ) -> None:
        parent.addChild(
            QTreeWidgetItem((label, self._format_amount(amount)))
        )

    @classmethod
    def _has_contributions_in_subtree(
        cls,
        position: FinancialStatementPosition,
        account_contributions_by_code: dict[
            str, list[BalanceSheetAccountContribution]
        ],
        presentation_contributions_by_code: dict[
            str, list[BalanceSheetPresentationContribution]
        ],
    ) -> bool:
        if any(
            contribution.amount != ZERO
            for contribution in account_contributions_by_code.get(
                position.code, ()
            )
        ) or any(
            contribution.amount != ZERO
            for contribution in presentation_contributions_by_code.get(
                position.code, ()
            )
        ):
            return True
        return any(
            cls._has_contributions_in_subtree(
                child,
                account_contributions_by_code,
                presentation_contributions_by_code,
            )
            for child in position.children
        )

    def _expand_all(self) -> None:
        self._show_contribution_details = True
        self._set_contribution_details_visible(True)

    def _collapse_all(self) -> None:
        self._show_contribution_details = False
        self._set_contribution_details_visible(False)

    def _set_contribution_details_visible(self, visible: bool) -> None:
        for tree in (self._assets_tree, self._liabilities_tree):
            if visible:
                stack = [
                    tree.topLevelItem(index)
                    for index in range(tree.topLevelItemCount())
                ]
                while stack:
                    item = stack.pop()
                    if not isinstance(
                        item.data(0, Qt.ItemDataRole.UserRole), str
                    ):
                        item.setHidden(False)
                    stack.extend(
                        item.child(index)
                        for index in range(item.childCount())
                    )
                tree.expandAll()
                continue

            stack = [
                tree.topLevelItem(index)
                for index in range(tree.topLevelItemCount())
            ]
            position_items: list[QTreeWidgetItem] = []
            while stack:
                item = stack.pop()
                if isinstance(item.data(0, Qt.ItemDataRole.UserRole), str):
                    position_items.append(item)
                stack.extend(
                    item.child(index) for index in range(item.childCount())
                )

            for item in position_items:
                item.setExpanded(True)

            for item in position_items:
                has_position_child = any(
                    isinstance(
                        item.child(index).data(
                            0, Qt.ItemDataRole.UserRole
                        ),
                        str,
                    )
                    for index in range(item.childCount())
                )
                has_detail_child = any(
                    not isinstance(
                        item.child(index).data(
                            0, Qt.ItemDataRole.UserRole
                        ),
                        str,
                    )
                    for index in range(item.childCount())
                )
                for index in range(item.childCount()):
                    child = item.child(index)
                    if not isinstance(
                        child.data(0, Qt.ItemDataRole.UserRole), str
                    ):
                        child.setHidden(True)
                if has_detail_child and not has_position_child:
                    item.setExpanded(False)

    @staticmethod
    def _expanded_position_codes(tree: QTreeWidget) -> set[str]:
        expanded: set[str] = set()
        stack = [
            tree.topLevelItem(index)
            for index in range(tree.topLevelItemCount())
        ]
        while stack:
            item = stack.pop()
            if item.isExpanded():
                code = item.data(0, Qt.ItemDataRole.UserRole)
                if isinstance(code, str):
                    expanded.add(code)
            stack.extend(item.child(index) for index in range(item.childCount()))
        return expanded

    @staticmethod
    def _restore_expanded_position_codes(
        tree: QTreeWidget,
        expanded_codes: set[str],
    ) -> None:
        stack = [
            tree.topLevelItem(index)
            for index in range(tree.topLevelItemCount())
        ]
        while stack:
            item = stack.pop()
            if item.data(0, Qt.ItemDataRole.UserRole) in expanded_codes:
                item.setExpanded(True)
            stack.extend(item.child(index) for index in range(item.childCount()))

    @staticmethod
    def _format_amount(
        amount: Decimal,
    ) -> str:
        """Formatiert einen Geldbetrag deutsch."""

        formatted = f"{amount:,.2f}"

        return (
            formatted
            .replace(",", "X")
            .replace(".", ",")
            .replace("X", ".")
        )

    def show_mapping_error(
        self,
        message: str,
    ) -> None:
        """Zeigt einen Fehler bei der Bilanzzuordnung an."""

        self._assets_tree.clear()
        self._liabilities_tree.clear()

        self._totals_label.setText(
            "Bilanz kann nicht vollständig ermittelt werden."
        )

        self._status_label.setText(message)
