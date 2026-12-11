from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from simpleob.domain.account import Account
from simpleob.domain.account_type import AccountType
from simpleob.domain.fiscal_year import FiscalYear
from simpleob.domain.template_account import TemplateAccount
from simpleob.reporting.account_activity_report import (
    AccountActivityReport,
    AccountActivityReportLine,
)
from simpleob.ui_qt.reports_widget import ReportsWidget

_APP = QApplication.instance() or QApplication([])


def test_account_activity_displays_counter_accounts_on_their_own_rows() -> None:
    later_line = AccountActivityReportLine(
        booking_date=date(2025, 3, 2),
        voucher_no="B-2",
        account_number="1200",
        description="Spätere Buchung",
        debit=Decimal("0.00"),
        credit=Decimal("30.00"),
        running_balance=Decimal("10.00"),
        booking_id=uuid4(),
        is_opening=False,
        counter_account_numbers=("2", "10"),
    )
    earlier_line = AccountActivityReportLine(
        booking_date=date(2025, 3, 1),
        voucher_no="B-1",
        account_number="1200",
        description="Frühere Buchung",
        debit=Decimal("40.00"),
        credit=Decimal("0.00"),
        running_balance=Decimal("40.00"),
        booking_id=uuid4(),
        is_opening=False,
        counter_account_numbers=(),
    )
    statement = AccountActivityReport(
        account_number="1200",
        lines=(later_line, earlier_line),
        opening_balance=Decimal("0.00"),
        ending_balance=Decimal("10.00"),
    )

    class Workspace:
        def build_account_activity_report(self, **_kwargs):
            return statement

    account = Account(
        TemplateAccount("1200", "Forderungen", AccountType.ASSET)
    )
    fiscal_year = FiscalYear(date(2025, 1, 1), date(2025, 12, 31))
    widget = ReportsWidget(
        context=SimpleNamespace(fiscal_year=fiscal_year),
        workspace=Workspace(),
        accounts=(account,),
        opening_balance_account_number="9000",
        pdf_reporting_service=object(),
    )
    widget._account_activity_account_list.item(0).setCheckState(
        Qt.CheckState.Checked
    )

    widget._refresh_account_activity()

    table = widget._account_activity_table
    assert table.columnCount() == 9
    assert tuple(
        table.horizontalHeaderItem(column).text()
        for column in range(table.columnCount())
    ) == (
        "Datum",
        "Beleg",
        "Konto",
        "Gegenkonto",
        "Bezeichnung",
        "Buchungstext",
        "Soll",
        "Haben",
        "Saldo",
    )
    assert table.item(0, 0).text() == "02.03.2025"
    assert table.item(0, 1).text() == "B-2"
    assert table.item(0, 2).text() == "1200"
    assert table.item(0, 3).text() == "2, 10"
    assert table.item(0, 4).text() == "Forderungen"
    assert table.item(0, 5).text() == "Spätere Buchung"
    assert table.item(0, 6).text() == "0.00"
    assert table.item(0, 7).text() == "30.00"
    assert table.item(0, 8).text() == "10.00"
    assert table.item(1, 0).text() == "01.03.2025"
    assert table.item(1, 3).text() == ""
    assert table.item(1, 5).text() == "Frühere Buchung"
    assert table.item(1, 6).text() == "40.00"
    assert table.item(1, 7).text() == "0.00"
    assert table.item(1, 8).text() == "40.00"
    assert statement.ending_balance == Decimal("10.00")
    widget.close()
