"""Tests für die gemeinsame Kontonummerneingabe und Präfixvorschläge."""

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from simpleob.domain.account import Account
from simpleob.domain.account_display import account_display_name, account_name_with_role
from simpleob.domain.account_type import AccountType
from simpleob.domain.person_account_role import PersonAccountRole
from simpleob.domain.template_account import TemplateAccount
from simpleob.services.csv_import_profile_store import CsvImportProfileStore
from simpleob.ui_qt.account_number_entry import (
    AccountNumberEntry,
    account_number_sort_key,
    unique_accounts_by_number,
)
from simpleob.ui_qt.bank_transaction_import_dialog import BankTransactionImportDialog
from simpleob.ui_qt.booking_frame import BookingFrame

_APP = QApplication.instance() or QApplication([])


def _accounts():
    return (
        Account(TemplateAccount("4100", "Bank A", AccountType.ASSET)),
        Account(TemplateAccount("4101", "Bank B", AccountType.ASSET)),
        Account(
            TemplateAccount("4102", "Debitor GmbH", AccountType.ASSET),
            person_account_role=PersonAccountRole.DEBITOR,
        ),
        Account(
            TemplateAccount("4103", "Kreditor GmbH", AccountType.LIABILITY),
            person_account_role=PersonAccountRole.KREDITOR,
        ),
        Account(TemplateAccount("4200", "Forderungen", AccountType.ASSET)),
        Account(TemplateAccount("1200", "Hausbank", AccountType.ASSET)),
    )


def _suggestions(entry: AccountNumberEntry, prefix: str) -> tuple[str, ...]:
    completer = entry.completer()
    completer.setCompletionPrefix(prefix)
    model = completer.completionModel()
    return tuple(
        model.index(row, 0).data()
        for row in range(model.rowCount())
    )


def test_suggestions_filter_by_number_prefix_and_empty_restores_all():
    entry = AccountNumberEntry(_accounts())
    all_names = tuple(account_display_name(account) for account in _accounts())

    prefix_4 = tuple(
        name for name, account in zip(all_names, _accounts())
        if account.number.startswith("4")
    )
    prefix_41 = tuple(
        name for name, account in zip(all_names, _accounts())
        if account.number.startswith("41")
    )
    assert _suggestions(entry, "4") == prefix_4
    assert _suggestions(entry, "41") == prefix_41
    assert _suggestions(entry, "410") == prefix_41[:4]
    assert _suggestions(entry, "") == tuple(
        account_display_name(account)
        for account in entry._accounts
    )

    entry.close()


def test_no_suggestion_keeps_manual_input_editable_and_unresolved():
    entry = AccountNumberEntry(_accounts())

    entry.setText("9999")

    assert _suggestions(entry, "9999") == ()
    assert entry.text() == "9999"
    assert entry.isEnabled()
    assert entry.account is None
    entry.close()


def test_accounts_sort_numerically_preserve_leading_zeroes_and_roles():
    debtor = Account(
        TemplateAccount("40", "Debitor", AccountType.ASSET),
        person_account_role=PersonAccountRole.DEBITOR,
    )
    creditor = Account(
        TemplateAccount("41", "Kreditor", AccountType.LIABILITY),
        person_account_role=PersonAccountRole.KREDITOR,
    )
    accounts = (
        Account(TemplateAccount("1002", "G/L", AccountType.ASSET)),
        Account(TemplateAccount("4", "Vier", AccountType.ASSET)),
        Account(TemplateAccount("1000", "Tausend", AccountType.ASSET)),
        Account(TemplateAccount("04", "Nullvier", AccountType.ASSET)),
        Account(TemplateAccount("100", "Hundert", AccountType.ASSET)),
        Account(TemplateAccount("0004", "Nullenvier", AccountType.ASSET)),
        Account(TemplateAccount("1001", "Tausend eins", AccountType.ASSET)),
        Account(TemplateAccount("40", "Sachkonto", AccountType.ASSET)),
        creditor,
        debtor,
    )

    ordered = unique_accounts_by_number(accounts)

    assert tuple(account.number for account in ordered) == (
        "0004",
        "04",
        "4",
        "40",
        "41",
        "100",
        "1000",
        "1001",
        "1002",
    )
    assert ordered[3] == debtor
    assert ordered[4] == creditor
    assert len({account.number for account in ordered}) == len(ordered)

    entry = AccountNumberEntry(accounts)
    assert tuple(account.number for account in entry._accounts) == tuple(
        account.number for account in ordered
    )
    entry.setText("0004")
    assert entry.account is not None
    assert entry.account.number == "0004"
    assert entry.text() == "0004"
    entry.completer().activated.emit(account_display_name(ordered[0]))
    assert entry.text() == "0004"
    entry.close()


def test_non_numeric_account_numbers_follow_numeric_numbers_deterministically():
    account_numbers = ("B2", "10", "A10", "2", "A2")

    assert tuple(sorted(account_numbers, key=account_number_sort_key)) == (
        "2",
        "10",
        "A10",
        "A2",
        "B2",
    )


def test_dropdown_arrow_opens_all_accounts_when_input_is_empty():
    entry = AccountNumberEntry(_accounts())
    entry.resize(220, 32)
    entry.show()
    _APP.processEvents()

    QTest.mouseClick(entry._dropdown_button, Qt.MouseButton.LeftButton)
    _APP.processEvents()

    assert entry.text() == ""
    assert entry.completer().popup().isVisible()
    assert entry.completer().completionModel().rowCount() == len(_accounts())

    entry.completer().popup().hide()
    entry.setText("41")
    QTest.mouseClick(entry._dropdown_button, Qt.MouseButton.LeftButton)
    _APP.processEvents()
    assert entry.completer().completionModel().rowCount() == 4

    entry.completer().popup().hide()
    entry.clear()
    QTest.mouseClick(entry._dropdown_button, Qt.MouseButton.LeftButton)
    _APP.processEvents()
    assert entry.completer().completionModel().rowCount() == len(_accounts())
    entry.close()


def test_keyboard_opens_full_list_and_can_choose_an_account():
    entry = AccountNumberEntry(_accounts())
    entry.show()
    entry.setFocus()
    _APP.processEvents()

    QTest.keyClick(entry, Qt.Key.Key_Down)
    _APP.processEvents()
    assert entry.completer().popup().isVisible()
    assert entry.completer().completionModel().rowCount() == len(_accounts())

    QTest.keyClick(entry, Qt.Key.Key_Down)
    QTest.keyClick(entry, Qt.Key.Key_Return)
    _APP.processEvents()
    assert entry.account is not None
    assert entry.text() == entry.account.number
    entry.close()


def test_filtering_does_not_replace_text_or_move_cursor():
    entry = AccountNumberEntry(_accounts())
    entry.show()
    entry.setFocus()
    QTest.keyClicks(entry, "41")
    _APP.processEvents()

    assert entry.text() == "41"
    assert entry.cursorPosition() == 2
    assert entry.completer().popup().isVisible()
    entry.close()


def test_selecting_a_filtered_suggestion_uses_full_account_number():
    entry = AccountNumberEntry(_accounts())
    entry.setText("41")
    suggestion = account_display_name(_accounts()[1])
    assert suggestion in _suggestions(entry, "41")

    entry.completer().activated.emit(suggestion)

    assert entry.text() == "4101"
    assert entry.account == _accounts()[1]
    entry.close()


def test_debtor_and_creditor_suggestions_keep_number_and_display_name():
    accounts = _accounts()
    entry = AccountNumberEntry(accounts)

    for account in accounts[2:4]:
        display_name = account_display_name(account)
        assert display_name in _suggestions(entry, "41")
        entry.completer().activated.emit(display_name)
        assert entry.text() == account.number
        assert entry.account == account
        assert account_name_with_role(account) in display_name

    entry.close()


def test_duplicate_number_prefers_person_account_metadata():
    ordinary = Account(
        TemplateAccount("4102", "Sachkonto-Bezeichnung", AccountType.ASSET)
    )
    debtor = _accounts()[2]
    entry = AccountNumberEntry((ordinary, debtor))

    assert _suggestions(entry, "41") == (account_display_name(debtor),)
    entry.setText("4102")
    assert entry.account == debtor
    entry.close()


def test_mouse_can_select_a_filtered_suggestion():
    entry = AccountNumberEntry(_accounts())
    entry.resize(240, 32)
    entry.show()
    entry.setText("41")
    entry.show_account_list()
    _APP.processEvents()
    popup = entry.completer().popup()
    index = entry.completer().completionModel().index(1, 0)
    assert popup.isVisible()

    QTest.mouseClick(popup.viewport(), Qt.MouseButton.LeftButton, pos=popup.visualRect(index).center())
    _APP.processEvents()

    assert entry.text() == "4101"
    assert entry.account == _accounts()[1]
    entry.close()


def test_booking_frame_and_bank_import_use_the_same_prefix_entry(tmp_path):
    parent = QWidget()
    accounts = _accounts()
    frame = BookingFrame(
        parent=parent,
        accounts=accounts,
        equity_contribution_account_numbers=frozenset(),
        on_booking_created=lambda *_args: None,
    )
    dialog = BankTransactionImportDialog(
        parent=parent,
        accounts=accounts,
        amount_entry_factory=frame.create_amount_entry,
        bank_account_numbers=frozenset(account.number for account in accounts),
        duplicate_lookup=lambda _transaction: None,
        post_proposal=lambda *_args, **_kwargs: None,
        profile_store=CsvImportProfileStore(tmp_path / "profiles.json"),
    )
    path = tmp_path / "bank.csv"
    path.write_text(
        "Transaction ID;Status;Settlement date (local);Counterparty name;Reference;"
        "Total amount (incl. VAT);Currency\n"
        "ID-1;completed;16.11.2026;Partner;Text;-1,00;EUR\n",
        encoding="utf-8",
    )
    dialog.load_csv(path)

    expected_order = tuple(
        sorted(accounts, key=lambda account: int(account.number))
    )
    expected_numbers = tuple(account.number for account in expected_order)
    assert tuple(account.number for account in frame._accounts) == expected_numbers
    assert tuple(account.number for account in dialog._accounts) == expected_numbers

    frame.update_accounts(
        accounts=tuple(reversed(accounts)),
        equity_contribution_account_numbers=frozenset(),
    )
    assert tuple(account.number for account in frame._accounts) == expected_numbers

    entries = (
        frame._rows[0].account_entry,
        dialog._bank_account_entry,
        dialog._counter_entries[0],
    )
    expected = _suggestions(entries[0], "41")
    for entry in entries[1:]:
        assert isinstance(entry, AccountNumberEntry)
        assert _suggestions(entry, "41") == expected

    for account in accounts[2:4]:
        display_name = account_display_name(account)
        frame_entry = frame._rows[0].account_entry
        frame_entry.completer().activated.emit(display_name)
        assert frame_entry.text() == account.number
        assert frame._rows[0].name_item.text() == account_name_with_role(account)

        counter_entry = dialog._counter_entries[0]
        counter_entry.completer().activated.emit(display_name)
        assert counter_entry.text() == account.number
        assert dialog._counter_account_names[0].text() == account_name_with_role(account)

    dialog.close()
    frame.close()
    parent.close()
