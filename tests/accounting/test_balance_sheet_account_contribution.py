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
from simpleob.domain.chart_of_accounts_template import ChartOfAccountsTemplate
from simpleob.domain.person_account_role import PersonAccountRole
from simpleob.domain.template_account import TemplateAccount
from simpleob.hgb.balance_sheet_structure import (
    create_hgb_balance_sheet_structure,
)


def _position(code: str) -> FinancialStatementPosition:
    assets, liabilities = create_hgb_balance_sheet_structure()
    return HgbFinancialStatementPositionProvider(
        (assets, liabilities)
    ).get(code)


def test_builder_collects_mapped_account_contributions_without_changing_amounts():
    assets, liabilities = create_hgb_balance_sheet_structure()
    bank = next(
        position
        for position in assets.children
        if position.code == "HGB.266.AKTIVA.B"
    )
    bank_position = next(
        position
        for position in bank.children
        if position.code == "HGB.266.AKTIVA.B.IV"
    )
    accounts = (
        TemplateAccount("1200", "Bank", AccountType.ASSET),
        TemplateAccount("1210", "Zweitbank", AccountType.ASSET),
    )
    chart = ChartOfAccountsTemplate(
        "Test",
        accounts,
        account_mapping_rules=(
            AccountMappingRule("1200", bank_position, None),
            AccountMappingRule("1210", bank_position, None),
        ),
    )
    builder = FinancialStatementBuilder(AccountMapper(chart))
    contributions = []

    amounts = builder.build(
        (
            AccountBalance("1200", debit=Decimal("125.00")),
            AccountBalance("1210", debit=Decimal("75.00")),
        ),
        root_positions=(assets, liabilities),
        account_contributions=contributions,
    )

    assert amounts[bank_position] == Decimal("200.00")
    assert amounts[assets] == Decimal("200.00")
    assert [(item.account_number, item.amount) for item in contributions] == [
        ("1200", Decimal("125.00")),
        ("1210", Decimal("75.00")),
    ]
    assert [item.account_description for item in contributions] == [
        "Bank",
        "Zweitbank",
    ]


def test_zero_balance_is_not_collected_as_contribution():
    assets, _liabilities = create_hgb_balance_sheet_structure()
    current_assets = next(
        position
        for position in assets.children
        if position.code == "HGB.266.AKTIVA.B"
    )
    position = next(
        position
        for position in current_assets.children
        if position.code == "HGB.266.AKTIVA.B.IV"
    )
    account = TemplateAccount("1200", "Bank", AccountType.ASSET)
    chart = ChartOfAccountsTemplate(
        "Test",
        (account,),
        account_mapping_rules=(AccountMappingRule("1200", position, None),),
    )
    contributions = []

    FinancialStatementBuilder(AccountMapper(chart)).build(
        (AccountBalance("1200"),),
        account_contributions=contributions,
    )

    assert contributions == []


def test_balance_sheet_stores_contributions_immutably():
    assets, liabilities = create_hgb_balance_sheet_structure()
    sheet = BalanceSheet(
        assets=assets,
        liabilities=liabilities,
        amounts={},
        account_contributions=(),
    )

    assert sheet.account_contributions == ()


@pytest.mark.parametrize(
    ("debit", "credit", "expected_code"),
    (
        ("125.00", "25.00", "HGB.266.AKTIVA.B.IV"),
        ("25.00", "125.00", "HGB.266.PASSIVA.C.2"),
    ),
)
def test_contribution_follows_balance_direction_and_mapper_result(
    debit: str,
    credit: str,
    expected_code: str,
):
    debit_position = _position("HGB.266.AKTIVA.B.IV")
    credit_position = _position("HGB.266.PASSIVA.C.2")
    account = TemplateAccount("1200", "Bank", AccountType.ASSET)
    chart = ChartOfAccountsTemplate(
        "Test",
        (account,),
        account_mapping_rules=(
            AccountMappingRule("1200", debit_position, credit_position),
        ),
    )
    mapper = AccountMapper(chart)
    balance = AccountBalance("1200", debit=Decimal(debit), credit=Decimal(credit))
    expected_position, expected_amount = mapper.map_balance(balance)
    contributions = []

    FinancialStatementBuilder(mapper).build(
        (balance,),
        account_contributions=contributions,
    )

    assert expected_position.code == expected_code
    assert contributions[0].position is expected_position
    assert contributions[0].amount == expected_amount


def test_negative_contribution_keeps_mapper_sign():
    position = _position("HGB.266.AKTIVA.B.IV")
    account = TemplateAccount("4930", "Bürobedarf", AccountType.EXPENSE)
    chart = ChartOfAccountsTemplate(
        "Test",
        (account,),
        account_mapping_rules=(
            AccountMappingRule("4930", position, None),
        ),
    )
    mapper = AccountMapper(chart)
    balance = AccountBalance("4930", credit=Decimal("75.00"))
    expected_position, expected_amount = mapper.map_balance(balance)
    contributions = []

    FinancialStatementBuilder(mapper).build(
        (balance,),
        account_contributions=contributions,
    )

    assert expected_position is position
    assert expected_amount == Decimal("-75.00")
    assert contributions[0].amount == Decimal("-75.00")


def test_person_account_contributions_use_role_and_balance_direction():
    receivable = _position("HGB.266.AKTIVA.B.II.1")
    payable = _position("HGB.266.PASSIVA.C.4")
    accounts = (
        TemplateAccount("10000", "Debitor A", AccountType.ASSET),
        TemplateAccount("70000", "Kreditor A", AccountType.LIABILITY),
    )
    chart = ChartOfAccountsTemplate(
        "Test",
        accounts,
        person_account_roles=(
            ("10000", PersonAccountRole.DEBITOR),
            ("70000", PersonAccountRole.KREDITOR),
        ),
    )
    mapper = AccountMapper(chart)
    balances = (
        AccountBalance("10000", debit=Decimal("125.00")),
        AccountBalance("70000", credit=Decimal("80.00")),
    )
    contributions = []

    FinancialStatementBuilder(mapper).build(
        balances,
        account_contributions=contributions,
    )

    by_account = {item.account_number: item for item in contributions}
    assert by_account["10000"].position.code == receivable.code
    assert by_account["10000"].amount == Decimal("125.00")
    assert by_account["70000"].position.code == payable.code
    assert by_account["70000"].amount == Decimal("80.00")


def test_equity_contribution_uses_existing_negative_debit_logic():
    position = _position("HGB.266.PASSIVA.A.IV")
    account = TemplateAccount("2978", "Verlustvortrag", AccountType.EQUITY)
    chart = ChartOfAccountsTemplate(
        "Test",
        (account,),
        account_mapping_rules=(
            AccountMappingRule("2978", position, None),
        ),
    )
    mapper = AccountMapper(chart)
    balance = AccountBalance("2978", debit=Decimal("3941.64"))
    expected_position, expected_amount = mapper.map_balance(balance)
    contributions = []

    FinancialStatementBuilder(mapper).build(
        (balance,),
        account_contributions=contributions,
    )

    assert expected_position is position
    assert expected_amount == Decimal("-3941.64")
    assert contributions[0].amount == expected_amount


def test_balance_sheet_preserves_actual_contribution_values():
    assets, liabilities = create_hgb_balance_sheet_structure()
    position = _position("HGB.266.AKTIVA.B.IV")
    contribution = BalanceSheetAccountContribution(
        position=position,
        account_number="1200",
        account_description="Bank",
        amount=Decimal("125.00"),
    )
    sheet = BalanceSheet(
        assets=assets,
        liabilities=liabilities,
        amounts={position: Decimal("125.00")},
        account_contributions=(contribution,),
    )

    assert sheet.account_contributions == (contribution,)
    assert sheet.account_contributions[0].position is position
    assert sheet.account_contributions[0].account_number == "1200"
    assert sheet.account_contributions[0].account_description == "Bank"
    assert sheet.account_contributions[0].amount == Decimal("125.00")


def test_build_without_contributions_is_backward_compatible():
    position = _position("HGB.266.AKTIVA.B.IV")
    account = TemplateAccount("1200", "Bank", AccountType.ASSET)
    chart = ChartOfAccountsTemplate(
        "Test",
        (account,),
        account_mapping_rules=(AccountMappingRule("1200", position, None),),
    )
    builder = FinancialStatementBuilder(AccountMapper(chart))
    balance = AccountBalance("1200", debit=Decimal("125.00"))

    previous_result = builder.build((balance,))
    current_result = builder.build((balance,), account_contributions=None)

    assert current_result == previous_result == {position: Decimal("125.00")}


def test_leaf_position_equals_sum_of_account_contributions():
    position = _position("HGB.266.AKTIVA.B.IV")
    accounts = (
        TemplateAccount("1200", "Bank", AccountType.ASSET),
        TemplateAccount("1210", "Zweitbank", AccountType.ASSET),
    )
    chart = ChartOfAccountsTemplate(
        "Test",
        accounts,
        account_mapping_rules=tuple(
            AccountMappingRule(account.account_number, position, None)
            for account in accounts
        ),
    )
    contributions = []
    amounts = FinancialStatementBuilder(AccountMapper(chart)).build(
        (
            AccountBalance("1200", debit=Decimal("125.00")),
            AccountBalance("1210", debit=Decimal("75.00")),
        ),
        root_positions=(position,),
        account_contributions=contributions,
    )

    assert amounts[position] == sum(
        (item.amount for item in contributions),
        start=Decimal("0.00"),
    )
