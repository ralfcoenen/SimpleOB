from decimal import Decimal

from PySide6.QtWidgets import QApplication

from simpleob.accounting.balance_sheet import BalanceSheet
from simpleob.accounting.financial_statement_position import (
    FinancialStatementPosition,
)
from simpleob.domain.balance_sheet_account_contribution import (
    BalanceSheetAccountContribution,
)
from simpleob.domain.balance_sheet_presentation_contribution import (
    BalanceSheetPresentationContribution,
    BalanceSheetPresentationContributionKind,
)
from simpleob.domain.money import ZERO
from simpleob.ui_qt.balance_sheet_frame import BalanceSheetFrame

_APP = QApplication.instance() or QApplication([])


def _sheet(
    *,
    account_contributions=(),
    presentation_contributions=(),
) -> tuple[BalanceSheet, FinancialStatementPosition]:
    leaf = FinancialStatementPosition("leaf", "Bankguthaben")
    branch = FinancialStatementPosition("branch", "Umlaufvermögen", (leaf,))
    assets = FinancialStatementPosition("assets", "Aktiva", (branch,))
    liabilities = FinancialStatementPosition("liabilities", "Passiva")
    sheet = BalanceSheet(
        assets=assets,
        liabilities=liabilities,
        amounts={
            assets: Decimal("9150.00"),
            branch: Decimal("9150.00"),
            leaf: Decimal("9150.00"),
            liabilities: Decimal("9150.00"),
        },
        account_contributions=tuple(account_contributions),
        presentation_contributions=tuple(presentation_contributions),
    )
    return sheet, leaf


def _find_item(tree, code: str):
    stack = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
    while stack:
        item = stack.pop()
        if item.data(0, 256) == code:
            return item
        stack.extend(item.child(i) for i in range(item.childCount()))
    raise AssertionError(f"Tree item {code} not found")


def test_account_and_calculated_contributions_render_with_signed_amounts():
    base_sheet, leaf = _sheet()
    sheet = BalanceSheet(
        assets=base_sheet.assets,
        liabilities=base_sheet.liabilities,
        amounts=base_sheet.amounts,
        account_contributions=(
            BalanceSheetAccountContribution(
                leaf, "1800", "Bankkonto", Decimal("8900.00")
            ),
            BalanceSheetAccountContribution(
                leaf, "1600", "Kasse", Decimal("250.00")
            ),
            BalanceSheetAccountContribution(
                leaf, "1810", "Überziehung", Decimal("-10.00")
            ),
        ),
        presentation_contributions=(
            BalanceSheetPresentationContribution(
                leaf,
                "Jahresergebnis aus GuV",
                Decimal("10.00"),
                BalanceSheetPresentationContributionKind.NET_INCOME,
            ),
        ),
    )
    original_amounts = dict(sheet.amounts)
    frame = BalanceSheetFrame()

    frame.update_balance_sheet(sheet)

    item = _find_item(frame._assets_tree, leaf.code)
    assert item.text(1) == "9.150,00"
    assert [item.child(i).text(0) for i in range(item.childCount())] == [
        "1600 Kasse",
        "1800 Bankkonto",
        "1810 Überziehung",
        "[Rechnerisch] Jahresergebnis aus GuV",
    ]
    assert [item.child(i).text(1) for i in range(item.childCount())] == [
        "250,00",
        "8.900,00",
        "-10,00",
        "10,00",
    ]
    assert dict(sheet.amounts) == original_amounts
    frame.close()


def test_expand_and_collapse_buttons_control_both_trees():
    base_sheet, leaf = _sheet()
    sheet = BalanceSheet(
        assets=base_sheet.assets,
        liabilities=base_sheet.liabilities,
        amounts=base_sheet.amounts,
        account_contributions=(
            BalanceSheetAccountContribution(
                leaf, "1800", "Bankkonto", Decimal("9000.00")
            ),
        ),
        presentation_contributions=(
            BalanceSheetPresentationContribution(
                leaf,
                "Jahresergebnis aus GuV",
                Decimal("150.00"),
                BalanceSheetPresentationContributionKind.NET_INCOME,
            ),
        ),
    )
    frame = BalanceSheetFrame()
    frame.update_balance_sheet(sheet)
    asset_root = frame._assets_tree.topLevelItem(0)
    liability_root = frame._liabilities_tree.topLevelItem(0)
    branch_item = _find_item(frame._assets_tree, "branch")
    leaf_item = _find_item(frame._assets_tree, leaf.code)

    frame._collapse_all_button.click()
    assert asset_root.isExpanded()
    assert branch_item.isExpanded()
    assert liability_root.isExpanded()
    assert not leaf_item.isExpanded()
    assert leaf_item.childCount() == 2
    assert all(
        not isinstance(leaf_item.child(index).data(0, 256), str)
        for index in range(leaf_item.childCount())
    )
    assert all(
        leaf_item.child(index).isHidden()
        for index in range(leaf_item.childCount())
    )

    frame.update_balance_sheet(sheet)
    leaf_item = _find_item(frame._assets_tree, leaf.code)
    assert _find_item(frame._assets_tree, "branch").isExpanded()
    assert not leaf_item.isExpanded()
    assert all(
        leaf_item.child(index).isHidden()
        for index in range(leaf_item.childCount())
    )

    frame._expand_all_button.click()
    leaf_item = _find_item(frame._assets_tree, leaf.code)
    assert _find_item(frame._assets_tree, "assets").isExpanded()
    assert _find_item(frame._assets_tree, "branch").isExpanded()
    assert leaf_item.isExpanded()
    assert _find_item(frame._liabilities_tree, "liabilities").isExpanded()
    assert [
        leaf_item.child(index).text(0)
        for index in range(leaf_item.childCount())
    ] == ["1800 Bankkonto", "[Rechnerisch] Jahresergebnis aus GuV"]
    assert all(
        not leaf_item.child(index).isHidden()
        for index in range(leaf_item.childCount())
    )

    frame.update_balance_sheet(sheet)
    refreshed_leaf = _find_item(frame._assets_tree, leaf.code)
    assert refreshed_leaf.isExpanded()
    assert all(
        not refreshed_leaf.child(index).isHidden()
        for index in range(refreshed_leaf.childCount())
    )
    assert _find_item(frame._assets_tree, "assets").isExpanded()

    frame.close()


def test_empty_positions_and_refresh_preserve_expansion_state():
    sheet, leaf = _sheet()
    frame = BalanceSheetFrame()
    frame.update_balance_sheet(sheet)
    leaf_item = _find_item(frame._assets_tree, leaf.code)
    assert leaf_item.childCount() == 0

    leaf_item.setExpanded(True)
    frame.update_balance_sheet(sheet)
    assert _find_item(frame._assets_tree, leaf.code).isExpanded()

    frame.close()


def test_zero_balance_position_with_only_zero_contributions_is_hidden():
    sheet, leaf = _sheet()
    zero_sheet = BalanceSheet(
        assets=sheet.assets,
        liabilities=sheet.liabilities,
        amounts={},
        account_contributions=(
            BalanceSheetAccountContribution(
                leaf, "1800", "Bankkonto", ZERO
            ),
        ),
        presentation_contributions=(
            BalanceSheetPresentationContribution(
                leaf,
                "Jahresergebnis aus GuV",
                ZERO,
                BalanceSheetPresentationContributionKind.NET_INCOME,
            ),
        ),
    )
    frame = BalanceSheetFrame()

    frame.update_balance_sheet(zero_sheet)

    assert frame._assets_tree.topLevelItemCount() == 0
    assert frame._liabilities_tree.topLevelItemCount() == 0
    frame.close()


def test_initial_balance_sheet_view_is_compact():
    detail = FinancialStatementPosition("detail", "Einzelkonto")
    leaf = FinancialStatementPosition("leaf", "Bankguthaben", (detail,))
    branch = FinancialStatementPosition("branch", "Umlaufvermögen", (leaf,))
    assets = FinancialStatementPosition("assets", "Aktiva", (branch,))
    liabilities = FinancialStatementPosition("liabilities", "Passiva")
    sheet = BalanceSheet(
        assets=assets,
        liabilities=liabilities,
        amounts={
            assets: Decimal("100.00"),
            branch: Decimal("100.00"),
            leaf: Decimal("100.00"),
            detail: Decimal("100.00"),
            liabilities: Decimal("100.00"),
        },
    )
    frame = BalanceSheetFrame()

    frame.update_balance_sheet(sheet)

    asset_root = _find_item(frame._assets_tree, assets.code)
    branch_item = _find_item(frame._assets_tree, branch.code)
    leaf_item = _find_item(frame._assets_tree, leaf.code)
    assert asset_root.isExpanded()
    assert branch_item.isExpanded()
    assert not leaf_item.isExpanded()
    frame.close()


def test_collapsed_hgb_position_stays_collapsed_after_refresh():
    sheet, _ = _sheet()
    branch = sheet.assets.children[0]
    frame = BalanceSheetFrame()
    frame.update_balance_sheet(sheet)
    branch_item = _find_item(frame._assets_tree, branch.code)
    assert branch_item.isExpanded()

    branch_item.setExpanded(False)
    frame.update_balance_sheet(sheet)

    assert not _find_item(frame._assets_tree, branch.code).isExpanded()
    frame.close()
