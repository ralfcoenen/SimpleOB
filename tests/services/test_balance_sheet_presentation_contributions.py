from decimal import Decimal

import pytest

from simpleob.accounting.account_balance import AccountBalance
from simpleob.accounting.balance_sheet import BalanceSheet
from simpleob.accounting.financial_statement_builder import (
    FinancialStatementBuilder,
)
from simpleob.accounting.financial_statement_position import (
    FinancialStatementPosition,
)
from simpleob.accounting.hgb_financial_statement_position_provider import (
    HgbFinancialStatementPositionProvider,
)
from simpleob.accounting.mapper import AccountMapper
from simpleob.domain.account_mapping_rule import AccountMappingRule
from simpleob.domain.account_type import AccountType
from simpleob.domain.balance_sheet_account_contribution import (
    BalanceSheetAccountContribution,
)
from simpleob.domain.accounting_control_accounts import (
    AccountingControlAccounts,
)
from simpleob.domain.balance_sheet_presentation_contribution import (
    BalanceSheetPresentationContribution,
    BalanceSheetPresentationContributionKind,
)
from simpleob.domain.chart_of_accounts_template import ChartOfAccountsTemplate
from simpleob.domain.profit_appropriation_annual_data import (
    ProfitAppropriationAnnualData,
)
from simpleob.domain.template_account import TemplateAccount
from simpleob.hgb.balance_sheet_structure import (
    NON_COVERED_EQUITY_DEFICIT_CODE,
    NON_COVERED_EQUITY_OFFSET_CODE,
    create_hgb_balance_sheet_structure,
)
from simpleob.services.closing_result import ClosingResult
from simpleob.services.profit_appropriation_presentation_service import (
    ProfitAppropriationPresentationService,
)
from simpleob.services.uncovered_equity_deficit_presentation_service import (
    UncoveredEquityDeficitPresentationService,
)


def _find(root: FinancialStatementPosition, code: str) -> FinancialStatementPosition:
    if root.code == code:
        return root
    for child in root.children:
        try:
            found = _find(child, code)
        except AssertionError:
            continue
        if found is not None:
            return found
    raise AssertionError(f"Position {code} not found")


def _position(code: str) -> FinancialStatementPosition:
    assets, liabilities = create_hgb_balance_sheet_structure()
    return HgbFinancialStatementPositionProvider((assets, liabilities)).get(code)


def _direct_contribution_amount(
    balance_sheet: BalanceSheet,
    code: str,
) -> Decimal:
    return sum(
        (
            contribution.amount
            for contribution in balance_sheet.account_contributions
            if contribution.position.code == code
        ),
        start=sum(
            (
                contribution.amount
                for contribution in balance_sheet.presentation_contributions
                if contribution.position.code == code
            ),
            start=Decimal("0.00"),
        ),
    )


def _assert_recursive_contribution_consistency(
    balance_sheet: BalanceSheet,
) -> None:
    def expected(position: FinancialStatementPosition) -> Decimal:
        direct = _direct_contribution_amount(balance_sheet, position.code)
        return direct + sum(
            (expected(child) for child in position.children),
            start=Decimal("0.00"),
        )

    for root in (balance_sheet.assets, balance_sheet.liabilities):
        for position in _walk(root):
            assert balance_sheet.amount_for(position) == expected(position)


def _walk(root: FinancialStatementPosition):
    yield root
    for child in root.children:
        yield from _walk(child)


@pytest.mark.parametrize("net_income", (Decimal("300.00"), Decimal("-300.00")))
def test_year_result_is_stored_as_replacement_delta(net_income: Decimal) -> None:
    assets, liabilities = create_hgb_balance_sheet_structure()
    result_position = _find(liabilities, "HGB.266.PASSIVA.A.V")
    account = TemplateAccount("8021", "Jahresergebniskonto", AccountType.EQUITY)
    chart = ChartOfAccountsTemplate(
        "Test",
        (account,),
        account_mapping_rules=(
            AccountMappingRule("8021", result_position, None),
        ),
    )
    mapper = AccountMapper(chart)
    balances = (AccountBalance("8021", debit=Decimal("100.00")),)
    accounts = []
    presentation = []

    amounts = FinancialStatementBuilder(mapper).build(
        balances=balances,
        root_positions=(assets, liabilities),
        closing_result=ClosingResult(net_income=net_income),
        result_position=result_position,
        account_contributions=accounts,
        presentation_contributions=presentation,
    )
    balance_sheet = BalanceSheet(
        assets=assets,
        liabilities=liabilities,
        amounts=amounts,
        account_contributions=tuple(accounts),
        presentation_contributions=tuple(presentation),
    )

    assert accounts[0].amount == Decimal("-100.00")
    assert amounts[result_position] == net_income
    assert sum(item.amount for item in presentation) == net_income + Decimal("100.00")
    assert _direct_contribution_amount(balance_sheet, result_position.code) == net_income


def test_uncovered_equity_deficit_adds_two_synthetic_contributions():
    assets, liabilities = create_hgb_balance_sheet_structure()
    cash = _find(assets, "HGB.266.AKTIVA.B.IV")
    current_assets = _find(assets, "HGB.266.AKTIVA.B")
    equity = _find(liabilities, "HGB.266.PASSIVA.A")
    capital = _find(liabilities, "HGB.266.PASSIVA.A.I")
    payables = _find(liabilities, "HGB.266.PASSIVA.C.4")
    current_liabilities = _find(liabilities, "HGB.266.PASSIVA.C")
    account_contributions = (
        BalanceSheetAccountContribution(
            position=cash,
            account_number="1200",
            account_description="Bank",
            amount=Decimal("2000.00"),
        ),
        BalanceSheetAccountContribution(
            position=capital,
            account_number="2900",
            account_description="Kapital",
            amount=Decimal("1000.00"),
        ),
        BalanceSheetAccountContribution(
            position=_find(liabilities, "HGB.266.PASSIVA.A.IV"),
            account_number="2970",
            account_description="Vortrag",
            amount=Decimal("-6000.00"),
        ),
        BalanceSheetAccountContribution(
            position=payables,
            account_number="3300",
            account_description="Verbindlichkeit",
            amount=Decimal("7000.00"),
        ),
    )
    raw = BalanceSheet(
        assets=assets,
        liabilities=liabilities,
        amounts={
            assets: Decimal("2000.00"),
            current_assets: Decimal("2000.00"),
            cash: Decimal("2000.00"),
            liabilities: Decimal("2000.00"),
            equity: Decimal("-5000.00"),
            capital: Decimal("1000.00"),
            _find(liabilities, "HGB.266.PASSIVA.A.IV"): Decimal("-6000.00"),
            current_liabilities: Decimal("7000.00"),
            payables: Decimal("7000.00"),
        },
        account_contributions=account_contributions,
    )

    presented = UncoveredEquityDeficitPresentationService.apply(raw)
    synthetic = presented.presentation_contributions

    assert len(synthetic) == 2
    assert {item.position.code for item in synthetic} == {
        NON_COVERED_EQUITY_DEFICIT_CODE,
        NON_COVERED_EQUITY_OFFSET_CODE,
    }
    assert all(
        item.kind is BalanceSheetPresentationContributionKind.UNCOVERED_EQUITY_DEFICIT
        and item.amount == Decimal("5000.00")
        for item in synthetic
    )
    _assert_recursive_contribution_consistency(presented)
    assert presented.amount_for(presented.assets) == raw.amount_for(raw.assets) + Decimal("5000.00")
    assert presented.amount_for(presented.liabilities) == raw.amount_for(raw.liabilities) + Decimal("5000.00")


def _appropriation_chart() -> tuple[ChartOfAccountsTemplate, AccountingControlAccounts]:
    assets, liabilities = create_hgb_balance_sheet_structure()
    positions = {
        code: _find(liabilities, code)
        for code in (
            "HGB.266.PASSIVA.A.III.1",
            "HGB.266.PASSIVA.A.III.4",
            "HGB.266.PASSIVA.A.IV",
            "HGB.266.PASSIVA.C.4",
        )
    }
    numbers = {
        "2930": "HGB.266.PASSIVA.A.III.1",
        "2960": "HGB.266.PASSIVA.A.III.4",
        "2970": "HGB.266.PASSIVA.A.IV",
        "3500": "HGB.266.PASSIVA.C.4",
    }
    chart = ChartOfAccountsTemplate(
        "Test",
        tuple(
            TemplateAccount(
                number,
                number,
                AccountType.LIABILITY if number == "3500" else AccountType.EQUITY,
            )
            for number in numbers
        ),
        account_mapping_rules=tuple(
            AccountMappingRule(number, None, positions[code])
            for number, code in numbers.items()
        ),
    )
    controls = AccountingControlAccounts(
        opening_balance_account="9000",
        income_summary_account="8990",
        profit_account="8020",
        loss_account="8021",
        profit_loss_carryforward_account="2970",
        statutory_reserve_account="2930",
        other_revenue_reserves_account="2960",
        distribution_liability_account="3500",
        depreciation_expense_account="6200",
        fixed_asset_disposal_gain_account="8820",
        fixed_asset_disposal_loss_account="6890",
    )
    return chart, controls


def test_profit_appropriation_preserves_accounts_and_documents_adjustments():
    assets, liabilities = create_hgb_balance_sheet_structure()
    cash = _find(assets, "HGB.266.AKTIVA.B.IV")
    capital = _find(liabilities, "HGB.266.PASSIVA.A.I")
    statutory = _find(liabilities, "HGB.266.PASSIVA.A.III.1")
    carryforward = _find(liabilities, "HGB.266.PASSIVA.A.IV")
    result = _find(liabilities, "HGB.266.PASSIVA.A.V")
    payables = _find(liabilities, "HGB.266.PASSIVA.C.4")
    chart, controls = _appropriation_chart()
    account_contributions = (
        BalanceSheetAccountContribution(
            position=cash,
            account_number="1200",
            account_description="Bank",
            amount=Decimal("17500.00"),
        ),
        BalanceSheetAccountContribution(
            position=capital,
            account_number="2900",
            account_description="Kapital",
            amount=Decimal("10000.00"),
        ),
        BalanceSheetAccountContribution(
            position=statutory,
            account_number="2930",
            account_description="Gesetzliche Rücklage",
            amount=Decimal("1500.00"),
        ),
        BalanceSheetAccountContribution(
            position=carryforward,
            account_number="2970",
            account_description="Vortrag",
            amount=Decimal("-4000.00"),
        ),
        BalanceSheetAccountContribution(
            position=result,
            account_number="8020",
            account_description="Jahresergebnis",
            amount=Decimal("10000.00"),
        ),
    )
    raw = BalanceSheet(
        assets=assets,
        liabilities=liabilities,
        amounts={
            assets: Decimal("17500.00"),
            cash: Decimal("17500.00"),
            liabilities: Decimal("17500.00"),
            capital: Decimal("10000.00"),
            statutory: Decimal("1500.00"),
            carryforward: Decimal("-4000.00"),
            result: Decimal("10000.00"),
            payables: Decimal("0.00"),
        },
        account_contributions=account_contributions,
    )
    data = ProfitAppropriationAnnualData(
        statutory_reserve_addition=Decimal("1500.00"),
        other_revenue_reserves_addition=Decimal("0.00"),
        statutory_reserve_release=Decimal("0.00"),
        other_revenue_reserves_release=Decimal("0.00"),
        distribution=Decimal("100.00"),
        profit_loss_carryforward=Decimal("0.00"),
    )

    presented = ProfitAppropriationPresentationService.apply(
        balance_sheet=raw,
        data=data,
        net_income=Decimal("10000.00"),
        previous_carryforward=Decimal("-4000.00"),
        chart_of_accounts=chart,
        control_accounts=controls,
    )

    assert tuple(
        (item.position.code, item.account_number, item.amount)
        for item in presented.account_contributions
    ) == tuple(
        (item.position.code, item.account_number, item.amount)
        for item in account_contributions
    )
    assert len(presented.presentation_contributions) == 4
    assert all(
        item.kind is BalanceSheetPresentationContributionKind.PROFIT_APPROPRIATION
        for item in presented.presentation_contributions
    )
    assert {item.position.code for item in presented.presentation_contributions} == {
        "HGB.266.PASSIVA.A.III.1",
        "HGB.266.PASSIVA.A.IV",
        "HGB.266.PASSIVA.A.V",
        "HGB.266.PASSIVA.C.4",
    }
    _assert_recursive_contribution_consistency(presented)
    assert presented.amount_for(presented.assets) == raw.amount_for(raw.assets)
    assert presented.amount_for(presented.liabilities) == raw.amount_for(raw.liabilities)


def test_profit_appropriation_does_not_absorb_preexisting_unexplained_difference():
    assets, liabilities = create_hgb_balance_sheet_structure()
    cash = _find(assets, "HGB.266.AKTIVA.B.IV")
    carryforward = _find(liabilities, "HGB.266.PASSIVA.A.IV")
    result_position = _find(liabilities, "HGB.266.PASSIVA.A.V")
    chart, controls = _appropriation_chart()
    raw = BalanceSheet(
        assets=assets,
        liabilities=liabilities,
        amounts={
            assets: Decimal("100.00"),
            cash: Decimal("100.00"),
            liabilities: Decimal("100.00"),
            carryforward: Decimal("100.00"),
            result_position: Decimal("100.00"),
        },
        account_contributions=(
            BalanceSheetAccountContribution(
                position=carryforward,
                account_number="2970",
                account_description="Vortrag",
                amount=Decimal("0.00"),
            ),
        ),
    )
    data = ProfitAppropriationAnnualData(
        statutory_reserve_addition=Decimal("0.00"),
        other_revenue_reserves_addition=Decimal("0.00"),
        statutory_reserve_release=Decimal("0.00"),
        other_revenue_reserves_release=Decimal("0.00"),
        distribution=Decimal("0.00"),
        profit_loss_carryforward=Decimal("0.00"),
    )

    presented = ProfitAppropriationPresentationService.apply(
        balance_sheet=raw,
        data=data,
        net_income=Decimal("100.00"),
        previous_carryforward=Decimal("0.00"),
        chart_of_accounts=chart,
        control_accounts=controls,
    )

    carryforward_contribution = next(
        item
        for item in presented.presentation_contributions
        if item.position.code == carryforward.code
    )
    assert carryforward_contribution.amount == Decimal("-100.00")
    assert presented.amount_for(carryforward) == Decimal("0.00")
    assert (
        presented.amount_for(carryforward)
        - _direct_contribution_amount(presented, carryforward.code)
    ) == Decimal("100.00")


def test_uncovered_deficit_does_not_absorb_preexisting_unexplained_difference():
    assets, liabilities = create_hgb_balance_sheet_structure()
    cash = _find(assets, "HGB.266.AKTIVA.B.IV")
    equity = _find(liabilities, "HGB.266.PASSIVA.A")
    capital = _find(liabilities, "HGB.266.PASSIVA.A.I")
    asset_deficit = _find(assets, NON_COVERED_EQUITY_DEFICIT_CODE)
    equity_offset = _find(equity, NON_COVERED_EQUITY_OFFSET_CODE)
    raw = BalanceSheet(
        assets=assets,
        liabilities=liabilities,
        amounts={
            assets: Decimal("100.00"),
            cash: Decimal("100.00"),
            liabilities: Decimal("100.00"),
            equity: Decimal("-50.00"),
            capital: Decimal("-50.00"),
            asset_deficit: Decimal("0.00"),
            equity_offset: Decimal("25.00"),
        },
    )

    presented = UncoveredEquityDeficitPresentationService.apply(raw)

    contributions_by_code = {
        item.position.code: item.amount
        for item in presented.presentation_contributions
    }
    assert contributions_by_code[NON_COVERED_EQUITY_DEFICIT_CODE] == Decimal("50.00")
    assert contributions_by_code[NON_COVERED_EQUITY_OFFSET_CODE] == Decimal("25.00")
    assert presented.amount_for(equity_offset) == Decimal("50.00")


def test_presentation_contribution_positions_follow_cloned_objects():
    assets, liabilities = create_hgb_balance_sheet_structure()
    cash = _find(assets, "HGB.266.AKTIVA.B.IV")
    result = _find(liabilities, "HGB.266.PASSIVA.A.V")
    contribution = BalanceSheet(
        assets=assets,
        liabilities=liabilities,
        amounts={
            assets: Decimal("100.00"),
            cash: Decimal("100.00"),
            liabilities: Decimal("100.00"),
            result: Decimal("100.00"),
        },
        presentation_contributions=(
            BalanceSheetPresentationContribution(
                position=result,
                description="Jahresergebnis aus GuV",
                amount=Decimal("100.00"),
                kind=BalanceSheetPresentationContributionKind.NET_INCOME,
            ),
        ),
    )
    chart, controls = _appropriation_chart()
    data = ProfitAppropriationAnnualData(
        statutory_reserve_addition=Decimal("0.00"),
        other_revenue_reserves_addition=Decimal("0.00"),
        statutory_reserve_release=Decimal("0.00"),
        other_revenue_reserves_release=Decimal("0.00"),
        distribution=Decimal("0.00"),
        profit_loss_carryforward=Decimal("0.00"),
    )

    presented = ProfitAppropriationPresentationService.apply(
        balance_sheet=contribution,
        data=data,
        net_income=Decimal("100.00"),
        previous_carryforward=Decimal("0.00"),
        chart_of_accounts=chart,
        control_accounts=controls,
    )

    assert presented.assets is not assets
    assert presented.liabilities is not liabilities
    for item in presented.presentation_contributions:
        assert item.position is not result
        assert item.position.code == result.code
