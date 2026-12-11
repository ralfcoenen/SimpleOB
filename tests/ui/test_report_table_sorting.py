from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QTableWidgetItem, QWidget

from simpleob.domain.account import Account
from simpleob.domain.account_type import AccountType
from simpleob.domain.booking import Booking
from simpleob.domain.booking_line import BookingLine
from simpleob.domain.entry_side import EntrySide
from simpleob.domain.fiscal_year import FiscalYear
from simpleob.domain.template_account import TemplateAccount
from simpleob.reporting.journal_report import JournalReport, JournalReportLine
from simpleob.reporting.trial_balance_report import (
    TrialBalanceReport,
    TrialBalanceReportRow,
)
from simpleob.ui_qt.main_window import MainWindow
from simpleob.ui_qt.reports_widget import ReportsWidget
from simpleob.ui_qt.table_sorting import BOOKING_ID_ROLE, SORT_VALUE_ROLE

_APP = QApplication.instance() or QApplication([])
_FISCAL_YEAR = FiscalYear(date(2025, 1, 1), date(2025, 12, 31))


def _account(number: str) -> Account:
    return Account(
        TemplateAccount(number, f"Konto {number}", AccountType.ASSET)
    )


def _reports_widget(workspace, *, accounts=()) -> ReportsWidget:
    return ReportsWidget(
        context=SimpleNamespace(fiscal_year=_FISCAL_YEAR),
        workspace=workspace,
        accounts=tuple(accounts),
        opening_balance_account_number="9000",
        pdf_reporting_service=object(),
    )


def test_reset_account_activity_selection_keeps_filters_and_list() -> None:
    widget = _reports_widget(object(), accounts=(_account("2"), _account("10")))
    account_list = widget._account_activity_account_list
    account_list.item(0).setCheckState(Qt.CheckState.Checked)
    account_list.item(1).setCheckState(Qt.CheckState.Checked)
    widget._account_activity_start_date.set_date(date(2025, 2, 1))
    widget._account_activity_end_date.set_date(date(2025, 9, 30))
    widget._account_activity_mode.setCurrentText("Zeitraumsaldo")

    widget._account_activity_reset_button.click()

    assert widget._selected_account_activity_numbers() == ()
    assert widget._account_activity_account_list is account_list
    assert account_list.count() == 2
    assert widget._account_activity_start_date.date_value() == date(2025, 2, 1)
    assert widget._account_activity_end_date.date_value() == date(2025, 9, 30)
    assert widget._account_activity_mode.currentText() == "Zeitraumsaldo"
    widget.close()


def test_account_activity_refresh_handles_empty_selection(monkeypatch) -> None:
    workspace = SimpleNamespace(build_account_activity_report=lambda **_kwargs: None)
    widget = _reports_widget(workspace, accounts=(_account("2"),))
    widget._account_activity_start_date.set_date(date(2025, 3, 1))
    widget._account_activity_end_date.set_date(date(2025, 10, 31))
    widget._account_activity_mode.setCurrentText("Zeitraumsaldo")
    widget._current_account_activity_reports = (object(),)
    widget._account_activity_table.setRowCount(1)
    widget._account_activity_table.setItem(0, 0, QTableWidgetItem("Altbestand"))
    widget._account_activity_balance_label.setText("Alter Saldo")
    critical_messages = []
    monkeypatch.setattr(
        "simpleob.ui_qt.reports_widget.QMessageBox.critical",
        lambda *_args: critical_messages.append(_args),
    )

    widget._refresh_account_activity()

    assert widget._current_account_activity_reports == ()
    assert widget._account_activity_table.rowCount() == 0
    assert widget._account_activity_balance_label.text() == ""
    assert widget._account_activity_start_date.date_value() == date(2025, 3, 1)
    assert widget._account_activity_end_date.date_value() == date(2025, 10, 31)
    assert widget._account_activity_mode.currentText() == "Zeitraumsaldo"
    assert critical_messages == []
    widget.close()


def test_trial_balance_rows_are_sorted_by_numeric_account_number() -> None:
    zero = Decimal("0.00")
    report = TrialBalanceReport(
        start_date=date(2025, 1, 1),
        end_date=date(2025, 12, 31),
        rows=tuple(
            TrialBalanceReportRow(number, zero, zero, zero, zero, zero, zero)
            for number in ("100", "10", "2")
        ),
    )
    widget = _reports_widget(
        SimpleNamespace(build_trial_balance_report=lambda **_kwargs: report)
    )

    widget._refresh_trial_balance()

    assert [
        widget._trial_balance_table.item(row, 0).text()
        for row in range(widget._trial_balance_table.rowCount())
    ] == ["2", "10", "100"]
    widget.close()


def _journal_report() -> JournalReport:
    lines = (
        JournalReportLine(
            uuid4(), 1, date(2025, 12, 1), "B-1", "Dezember", "100", EntrySide.DEBIT, Decimal("1.00")
        ),
        JournalReportLine(
            uuid4(), 2, date(2025, 1, 10), "B-2", "Januar 10", "10", EntrySide.DEBIT, Decimal("2.00")
        ),
        JournalReportLine(
            uuid4(), 3, date(2025, 1, 2), "B-3", "Januar 2", "2", EntrySide.DEBIT, Decimal("3.00")
        ),
    )
    return JournalReport(date(2025, 1, 1), date(2025, 12, 31), lines)


def test_reports_journal_sorts_date_chronologically_and_account_numerically() -> None:
    report = _journal_report()
    workspace = SimpleNamespace(
        build_journal_report=lambda **_kwargs: report,
    )
    widget = _reports_widget(workspace)
    widget._refresh_journal()
    header = widget._journal_table.horizontalHeader()

    header.sectionClicked.emit(1)
    assert [
        widget._journal_table.item(row, 1).text()
        for row in range(widget._journal_table.rowCount())
    ] == ["02.01.2025", "10.01.2025", "01.12.2025"]
    header.sectionClicked.emit(1)
    assert [
        widget._journal_table.item(row, 1).text()
        for row in range(widget._journal_table.rowCount())
    ] == ["01.12.2025", "10.01.2025", "02.01.2025"]

    header.sectionClicked.emit(4)
    assert [
        widget._journal_table.item(row, 4).text()
        for row in range(widget._journal_table.rowCount())
    ] == ["2", "10", "100"]
    header.sectionClicked.emit(4)
    assert [
        widget._journal_table.item(row, 4).text()
        for row in range(widget._journal_table.rowCount())
    ] == ["100", "10", "2"]
    widget.close()


def _booking(day: date, number: str, description: str) -> Booking:
    return Booking(
        booking_date=day,
        description=description,
        lines=(
            BookingLine(number, EntrySide.DEBIT, Decimal("1.00")),
            BookingLine("9000", EntrySide.CREDIT, Decimal("1.00")),
        ),
    )


class _JournalHarness:
    _format_amount = staticmethod(MainWindow._format_amount)

    def __init__(self) -> None:
        self._journal_tab = QWidget()
        self._accounts = tuple(_account(number) for number in ("2", "10", "100", "9000"))
        self._workspace = SimpleNamespace(
            journal=(
                _booking(date(2025, 12, 1), "100", "Dezember"),
                _booking(date(2025, 1, 10), "10", "Januar 10"),
                _booking(date(2025, 1, 2), "2", "Januar 2"),
            )
        )
        self._reports_widget = None
        self._refresh_journal = lambda: MainWindow._refresh_journal(self)
        self._reverse_selected_journal_booking = lambda: None
        self._export_journal_pdf = lambda: None


def test_main_journal_sorting_uses_dates_and_survives_booking_row_moves() -> None:
    window = _JournalHarness()
    MainWindow._create_journal_tab(window)
    table = window._journal_table
    header = table.horizontalHeader()

    header.sectionClicked.emit(0)
    dates = [
        table.item(row, 0).data(SORT_VALUE_ROLE)
        for row in range(table.rowCount())
    ]
    assert dates == sorted(dates)
    booking_dates = {
        booking.booking_id: booking.booking_date
        for booking in window._workspace.journal
    }
    assert all(
        booking_dates[table.item(row, 0).data(BOOKING_ID_ROLE)]
        == table.item(row, 0).data(SORT_VALUE_ROLE)
        for row in range(table.rowCount())
    )
    header.sectionClicked.emit(0)
    dates = [
        table.item(row, 0).data(SORT_VALUE_ROLE)
        for row in range(table.rowCount())
    ]
    assert dates == sorted(dates, reverse=True)

    header.sectionClicked.emit(3)
    account_numbers = [
        table.item(row, 3).data(SORT_VALUE_ROLE)
        for row in range(table.rowCount())
    ]
    assert account_numbers == sorted(account_numbers)
    header.sectionClicked.emit(3)
    account_numbers = [
        table.item(row, 3).data(SORT_VALUE_ROLE)
        for row in range(table.rowCount())
    ]
    assert account_numbers == sorted(account_numbers, reverse=True)
    window._journal_tab.close()
