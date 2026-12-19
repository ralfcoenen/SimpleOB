"""Dialog zur Prüfung und bestätigten Übernahme von Bankumsätzen."""

import csv
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from simpleob.amount_input import format_german_amount
from simpleob.domain.account import Account
from simpleob.domain.account_display import account_display_name, account_name_with_role
from simpleob.domain.bank_booking_proposal import (
    BankBookingProposal,
    CounterBookingLineProposal,
    build_booking_proposals,
)
from simpleob.domain.bank_transaction import (
    BankTransaction,
    TransactionImportStatus,
)
from simpleob.domain.entry_side import EntrySide
from simpleob.importers.bank_csv_errors import BankCsvImportError
from simpleob.importers.profile_csv_importer import ProfileCsvImporter
from simpleob.services.csv_import_profile_store import (
    CsvImportProfileError,
    CsvImportProfileStore,
)
from simpleob.ui_qt.account_number_entry import (
    AccountNumberEntry,
    unique_accounts_by_number,
)
from simpleob.ui_qt.booking_frame import BookingFrame
from simpleob.ui_qt.csv_import_profile_dialog import CsvImportProfileDialog


def _set_comfortable_minimum_height(
    widget: QWidget,
    *,
    minimum: int = 28,
) -> None:
    """Hält Eingaben und Schaltflächen mindestens so hoch wie ihre native Darstellung."""

    widget.setMinimumHeight(max(minimum, widget.sizeHint().height()))


class CounterBookingLinesDialog(QDialog):
    """Bearbeitet mehrere Gegenbuchungszeilen mit Decimal-Summenprüfung."""

    def __init__(
        self,
        *,
        parent: QWidget,
        bank_amount: Decimal,
        accounts: tuple[Account, ...],
        lines: tuple[CounterBookingLineProposal, ...],
        amount_entry_factory: Callable[[], QLineEdit],
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Gegenbuchungszeilen aufteilen")
        available = self.screen().availableGeometry()
        minimum_width = min(560, available.width())
        minimum_height = min(320, available.height())
        self.setMinimumSize(minimum_width, minimum_height)
        self.resize(
            min(820, max(minimum_width, available.width() - 48)),
            min(440, max(minimum_height, available.height() - 60)),
        )
        self.setSizeGripEnabled(True)
        self._bank_amount = abs(bank_amount)
        self._accounts = accounts
        self._amount_entry_factory = amount_entry_factory
        self._rows: list[dict[str, QWidget]] = []
        self._counter_lines: tuple[CounterBookingLineProposal, ...] | None = None

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"Bankbetrag: {format_german_amount(self._bank_amount)} €"))
        self._table = QTableWidget(0, 3, self)
        self._table.setHorizontalHeaderLabels(("Gegenkonto", "Teilbetrag (€)", ""))
        self._table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._table.setColumnWidth(0, 430)
        self._table.setColumnWidth(1, 150)
        self._table.setColumnWidth(2, 120)
        self._table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self._table)

        row_buttons = QHBoxLayout()
        self._add_line_button = QPushButton("Gegenbuchungszeile hinzufügen")
        self._add_line_button.clicked.connect(self._add_line)
        row_buttons.addWidget(self._add_line_button)
        row_buttons.addStretch(1)
        layout.addLayout(row_buttons)

        self._sum_label = QLabel()
        self._sum_label.setWordWrap(True)
        layout.addWidget(self._sum_label)
        self._validation_label = QLabel()
        self._validation_label.setWordWrap(True)
        self._validation_label.setStyleSheet("color: #9b1c1c; font-weight: bold;")
        layout.addWidget(self._validation_label)

        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self._buttons.accepted.connect(self._accept_if_valid)
        self._buttons.rejected.connect(self.reject)
        layout.addWidget(self._buttons)

        for line in lines:
            self._append_line(line.account_number, format_german_amount(line.amount))
        self._refresh_totals()

    @property
    def counter_lines(self) -> tuple[CounterBookingLineProposal, ...] | None:
        """Zeilen nur nach gültiger Bestätigung; bei Abbruch bleibt None erhalten."""
        return self._counter_lines

    def _append_line(self, account_number: str | None, amount: str) -> None:
        row = self._table.rowCount()
        self._table.insertRow(row)
        account_entry = AccountNumberEntry(self._accounts)
        _set_comfortable_minimum_height(account_entry)
        if account_number is not None:
            account_entry.setText(account_number)
        account_name = QLabel()
        account_name.setText(
            account_name_with_role(account_entry.account)
            if account_entry.account is not None
            else ""
        )
        account_entry.textChanged.connect(
            lambda _text, entry=account_entry, label=account_name:
            self._refresh_account_field(entry, label)
        )
        account_holder = QWidget()
        account_holder.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Minimum,
        )
        account_layout = QVBoxLayout(account_holder)
        account_layout.setContentsMargins(0, 0, 0, 0)
        account_layout.setSpacing(0)
        account_name.setToolTip(
            account_display_name(account_entry.account)
            if account_entry.account is not None
            else ""
        )
        account_layout.addWidget(account_entry)
        account_layout.addWidget(account_name)
        self._table.setCellWidget(row, 0, account_holder)

        amount_edit = self._amount_entry_factory()
        amount_edit.setText(amount)
        amount_edit.setProperty("amountNormalized", True)
        amount_edit.setPlaceholderText("z. B. 100,00")
        amount_edit.textChanged.connect(
            lambda _text, entry=amount_edit:
            BookingFrame._mark_amount_entry_unformatted(entry)
        )
        amount_edit.textChanged.connect(self._refresh_totals)
        self._table.setCellWidget(row, 1, amount_edit)

        remove_button = QPushButton("Entfernen")
        _set_comfortable_minimum_height(remove_button)
        state = {
            "account": account_entry,
            "account_name": account_name,
            "amount": amount_edit,
            "remove": remove_button,
        }
        remove_button.clicked.connect(lambda _checked=False, item=state: self._remove_line(item))
        self._table.setCellWidget(row, 2, remove_button)
        self._table.setRowHeight(
            row,
            max(60, account_holder.sizeHint().height() + 4),
        )
        self._rows.append(state)
        self._refresh_totals()

    @staticmethod
    def _refresh_account_name(entry: AccountNumberEntry, label: QLabel) -> None:
        account = entry.account
        label.setText(account_name_with_role(account) if account is not None else "")

    def _refresh_account_field(
        self, entry: AccountNumberEntry, label: QLabel
    ) -> None:
        self._refresh_account_name(entry, label)
        self._refresh_totals()

    def _add_line(self) -> None:
        remaining = self._bank_amount - self._current_total()
        self._append_line(None, format_german_amount(max(remaining, Decimal("0.00"))))

    def _remove_line(self, state: dict[str, QWidget]) -> None:
        if len(self._rows) <= 1:
            return
        row = self._rows.index(state)
        self._rows.pop(row)
        self._table.removeRow(row)
        self._refresh_totals()

    def _current_total(self) -> Decimal:
        total = Decimal("0.00")
        for state in self._rows:
            try:
                total += _parse_amount_entry(state["amount"])
            except ValueError:
                continue
        return total

    def _refresh_totals(self, *_args) -> None:
        total = self._current_total()
        difference = self._bank_amount - total
        self._sum_label.setText(
            f"Zugeordnet: {format_german_amount(total)} €  |  "
            f"Bankbetrag: {format_german_amount(self._bank_amount)} €  |  "
            f"Differenz: {format_german_amount(difference)} €"
        )
        errors: list[str] = []
        if not self._rows:
            errors.append("Mindestens eine Gegenbuchungszeile ist erforderlich.")
        for index, state in enumerate(self._rows, start=1):
            account_entry = state["account"]
            if account_entry.account is None:
                value = account_entry.text().strip()
                errors.append(
                    f"Unbekannte Kontonummer in Gegenzeile {index}: {value}."
                    if value
                    else f"Für Gegenzeile {index} wurde kein Konto ausgewählt."
                )
            try:
                amount = _parse_amount_entry(state["amount"])
            except ValueError:
                errors.append(f"Der Betrag in Gegenzeile {index} ist ungültig.")
            else:
                if amount <= Decimal("0.00"):
                    errors.append(f"Der Betrag in Gegenzeile {index} muss größer als 0,00 € sein.")
        if difference != Decimal("0.00"):
            if difference > 0:
                errors.append(f"Es fehlen {format_german_amount(difference)} €.")
            else:
                errors.append(f"Die Aufteilung überschreitet den Bankbetrag um {format_german_amount(-difference)} €.")
        self._validation_label.setText("\n".join(errors))
        self._buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(not errors)
        for state in self._rows:
            state["remove"].setEnabled(len(self._rows) > 1)

    def _accept_if_valid(self) -> None:
        self._refresh_totals()
        if self._validation_label.text():
            return
        self._counter_lines = tuple(
            CounterBookingLineProposal(
                state["account"].account.number,
                _parse_amount_entry(state["amount"]),
            )
            for state in self._rows
        )
        self.accept()


class BankTransactionImportDialog(QDialog):
    """Liest CSV anhand globaler Profile und zeigt editierbare Vorschläge."""

    _COLUMNS = ("Übernehmen", "Buchungsdatum", "Zahlungspartner", "Referenz",
                "Betrag", "Gegenkonto", "Buchungstext", "Importstatus",
                "Transaktions-ID", "CSV-Status", "Transaktionsdatum")

    def __init__(
        self,
        *,
        parent: QWidget,
        accounts: tuple[Account, ...],
        amount_entry_factory: Callable[[], QLineEdit],
        bank_account_numbers: frozenset[str],
        duplicate_lookup: Callable[[BankTransaction], object | None],
        post_proposal: Callable[..., object],
        journal=(),
        profile_store: CsvImportProfileStore | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Bankumsätze importieren")
        self.resize(1250, 650)
        self._profile_store = profile_store if profile_store is not None else CsvImportProfileStore()
        self._profiles = self._profile_store.load()
        self._csv_path: Path | None = None
        self._accounts = tuple(
            account
            for account in unique_accounts_by_number(accounts)
            if account.is_active
        )
        self._amount_entry_factory = amount_entry_factory
        self._account_by_number = {account.number: account for account in self._accounts}
        self._bank_accounts = unique_accounts_by_number(
            tuple(
                self._account_by_number[number]
                for number in bank_account_numbers
                if number in self._account_by_number
            )
        )
        self._duplicate_lookup = duplicate_lookup
        self._post_proposal = post_proposal
        self._journal = tuple(journal)
        self._proposals: dict[int, BankBookingProposal] = {}
        self._transactions: dict[int, BankTransaction] = {}
        self._row_blocked_reasons: dict[int, str] = {}
        self._counter_entries: dict[int, AccountNumberEntry] = {}
        self._counter_account_names: dict[int, QLabel] = {}
        self._counter_account_errors: dict[int, str] = {}
        self._counter_summary_labels: dict[int, QLabel] = {}
        self._counter_split_buttons: dict[int, QPushButton] = {}
        self._errors: tuple[str, ...] = ()
        self._success_count = 0

        layout = QVBoxLayout(self)
        profile_row = QHBoxLayout()
        profile_row.addWidget(QLabel("CSV-Importprofil (alle Mandanten):"))
        self._profile_combo = QComboBox()
        for profile in self._profiles:
            self._profile_combo.addItem(profile.name, profile)
        profile_row.addWidget(self._profile_combo, 1)
        self._new_profile_button = QPushButton("Neues Profil …")
        self._edit_profile_button = QPushButton("Profil bearbeiten …")
        self._new_profile_button.clicked.connect(lambda: self._edit_profile(new=True))
        self._edit_profile_button.clicked.connect(lambda: self._edit_profile(new=False))
        profile_row.addWidget(self._new_profile_button)
        profile_row.addWidget(self._edit_profile_button)
        layout.addLayout(profile_row)
        self._synthetic_notice = QLabel()
        self._synthetic_notice.setWordWrap(True)
        layout.addWidget(self._synthetic_notice)

        file_row = QHBoxLayout()
        self._file_name = QLabel("Keine Datei ausgewählt")
        self._choose_file_button = QPushButton("CSV-Importassistent …")
        self._choose_file_button.clicked.connect(self._choose_file)
        file_row.addWidget(self._choose_file_button)
        file_row.addWidget(self._file_name, 1)
        layout.addLayout(file_row)

        bank_row = QHBoxLayout()
        bank_row.addWidget(QLabel("Bank-Sachkonto:"))
        self._bank_account_entry = AccountNumberEntry(self._bank_accounts)
        self._bank_account_entry.setPlaceholderText("Kontonummer eingeben oder auswählen")
        self._bank_account_name = QLabel()
        bank_row.addWidget(self._bank_account_entry)
        bank_row.addWidget(self._bank_account_name, 1)
        layout.addLayout(bank_row)
        self._bank_account_error = QLabel()
        self._bank_account_error.setStyleSheet("color: #9b1c1c;")
        layout.addWidget(self._bank_account_error)
        self._bank_account_entry.textChanged.connect(self._bank_account_changed)

        self._summary = QLabel("Noch keine Umsätze eingelesen.")
        self._summary.setWordWrap(True)
        layout.addWidget(self._summary)
        self._error_label = QLabel()
        self._error_label.setWordWrap(True)
        self._error_label.setStyleSheet("color: #9b1c1c;")
        layout.addWidget(self._error_label)

        self._table = QTableWidget(0, len(self._COLUMNS), self)
        self._table.setHorizontalHeaderLabels(self._COLUMNS)
        self._table.setAlternatingRowColors(True)
        self._table.setWordWrap(True)
        self._table.setMinimumHeight(300)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.setColumnWidth(0, 85)
        self._table.setColumnWidth(1, 110)
        self._table.setColumnWidth(2, 180)
        self._table.setColumnWidth(3, 180)
        self._table.setColumnWidth(4, 110)
        self._table.setColumnWidth(5, 350)
        self._table.setColumnWidth(6, 220)
        self._raw_table = QTableWidget()
        self._raw_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        tabs = QTabWidget()
        tabs.addTab(self._table, "Interpretierte Umsätze / Buchungsvorschläge")
        tabs.addTab(self._raw_table, "CSV-Originalwerte")
        layout.addWidget(tabs, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self._post_button = QPushButton("Ausgewählte Umsätze buchen …")
        self._post_button.setEnabled(False)
        self._post_button.clicked.connect(self._confirm_selected)
        buttons.addButton(self._post_button, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._profile_combo.currentIndexChanged.connect(self._profile_changed)
        self._bank_account_changed()
        self._profile_changed()

    @property
    def success_count(self) -> int:
        """Anzahl der in dieser Dialogsitzung erfolgreich übernommenen Umsätze."""
        return self._success_count

    @property
    def transactions(self) -> tuple[BankTransaction, ...]:
        return tuple(self._transactions[row] for row in sorted(self._transactions))

    def _clear_preview(self):
        self._table.setRowCount(0)
        self._raw_table.clear()
        self._raw_table.setRowCount(0)
        self._proposals.clear()
        self._transactions.clear()
        self._row_blocked_reasons.clear()
        self._counter_entries.clear()
        self._counter_account_names.clear()
        self._counter_account_errors.clear()
        self._counter_summary_labels.clear()
        self._counter_split_buttons.clear()
        self._errors = ()
        self._error_label.clear()
        self._update_post_enabled()

    def _profile_changed(self, *_args):
        self._clear_preview()
        profile = self._profile_combo.currentData()
        self._edit_profile_button.setEnabled(profile is not None)
        self._choose_file_button.setEnabled(True)
        self._summary.setText("Profil geändert. CSV-Datei auswählen und neu einlesen." if profile else "Bitte zuerst ein Profil erstellen.")
        self._synthetic_notice.setText(
            "Synthetisches Qonto-Testformat: Kompatibilität mit originalen Qonto-Exporten ist nicht bestätigt."
            if profile and profile.import_source.value == "qonto_csv" else
            "CSV-Datei und Interpretation vor der Buchungsübernahme prüfen."
        )

    def start_import_assistant(self, *, profile=None, csv_path=None, edit_mapping=False, persist_profile=False):
        """Führt den Assistenten aus und übernimmt nur die dort geprüften Umsätze."""
        self._clear_preview()
        try:
            latest = self._profile_store.load()
            assistant = CsvImportProfileDialog(
                parent=self, profile=profile, profiles=latest, csv_path=csv_path,
                profile_store=self._profile_store, edit_mapping=edit_mapping,
                persist_profile=persist_profile,
            )
            if assistant.exec() != QDialog.DialogCode.Accepted or assistant.profile is None:
                return False
            self._profiles = self._profile_store.load()
        except CsvImportProfileError as exc:
            self._error_label.setText(str(exc))
            return False
        self._profile_combo.blockSignals(True)
        self._profile_combo.clear()
        for saved in self._profiles:
            self._profile_combo.addItem(saved.name, saved)
        selected = next(index for index, saved in enumerate(self._profiles) if saved.profile_id == assistant.profile.profile_id)
        self._profile_combo.setCurrentIndex(selected)
        self._profile_combo.blockSignals(False)
        self._profile_changed()
        self._csv_path = assistant._csv_path
        self._file_name.setText(self._csv_path.name)
        self._show_checked_original_values(assistant.transactions)
        self._load_transactions(assistant.transactions)
        return True

    def _edit_profile(self, *, new):
        self.start_import_assistant(
            profile=None if new else self._profile_combo.currentData(),
            csv_path=self._csv_path, edit_mapping=True, persist_profile=not new,
        )

    def _show_checked_original_values(self, transactions):
        self._raw_table.clear()
        if not transactions:
            self._raw_table.setRowCount(0)
            return
        self._raw_table.setColumnCount(len(transactions[0].source_record.headers) + 1)
        self._raw_table.setHorizontalHeaderLabels(["CSV-Zeile", *transactions[0].source_record.headers])
        self._raw_table.setRowCount(len(transactions))
        for row, transaction in enumerate(transactions):
            record = transaction.source_record
            for column, value in enumerate([str(record.line_number), *record.values]):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                self._raw_table.setItem(row, column, item)

    def _show_original_values(self, path, profile):
        with path.open(encoding=profile.encoding, newline="") as stream:
            reader = csv.reader(stream, delimiter=profile.delimiter, strict=True)
            headers = next(reader, [])
            self._raw_table.setColumnCount(len(headers) + 1)
            self._raw_table.setHorizontalHeaderLabels(["CSV-Zeile", *headers])
            for values in reader:
                if not values:
                    continue
                row = self._raw_table.rowCount()
                self._raw_table.insertRow(row)
                if len(values) + 1 > self._raw_table.columnCount():
                    self._raw_table.setColumnCount(len(values) + 1)
                for column, value in enumerate([str(reader.line_num), *values]):
                    self._raw_table.setItem(row, column, QTableWidgetItem(value))

    def load_csv(self, path: Path) -> None:
        """Liest ausschließlich mit dem aktuell ausgewählten Profil."""
        self._clear_preview()
        self._csv_path = path
        profile = self._profile_combo.currentData()
        if profile is None:
            self._error_label.setText("Bitte zuerst ein CSV-Importprofil auswählen.")
            return
        self._file_name.setText(path.name)
        try:
            try:
                self._show_original_values(path, profile)
            except (OSError, UnicodeError, csv.Error):
                # Die strenge Parserprüfung liefert die für die Übernahme maßgeblichen Fehler.
                pass
            transactions = ProfileCsvImporter(profile).load(path)
        except BankCsvImportError as exc:
            self._errors = exc.errors
            self._error_label.setText("\n".join(exc.errors))
            self._summary.setText(
                "Die Datei konnte wegen Importfehlern nicht vollständig eingelesen "
                f"werden; {len(exc.errors)} zeilenbezogene Importfehler."
            )
            self._update_post_enabled()
            return

        self._show_checked_original_values(transactions)
        self._load_transactions(transactions)

    def _load_transactions(self, transactions):
        """Verwendet für direkte Importe und den Assistenten dieselben Vorschläge."""
        self._error_label.clear()
        proposal_by_id = {
            proposal.transaction.external_transaction_id: proposal
            for proposal in build_booking_proposals(transactions)
        }
        ready_count = 0
        duplicate_count = 0
        duplicate_check_failures = 0
        for transaction in transactions:
            row = self._table.rowCount()
            self._table.insertRow(row)
            self._transactions[row] = transaction
            proposal = proposal_by_id.get(transaction.external_transaction_id)
            is_ready = transaction.import_validation_status is TransactionImportStatus.READY
            duplicate_id = None
            if is_ready:
                ready_count += 1
                try:
                    duplicate_id = self._duplicate_lookup(transaction)
                except Exception as exc:  # Ein fehlgeschlagener Check darf keine Buchung freigeben.
                    duplicate_id = f"Prüfung fehlgeschlagen: {exc}"
                    duplicate_check_failures += 1
                if duplicate_id is not None:
                    if not str(duplicate_id).startswith("Prüfung fehlgeschlagen:"):
                        duplicate_count += 1
            if proposal is not None:
                bank_account = self._bank_account_entry.account
                proposal.bank_account_number = (
                    bank_account.number if bank_account is not None else None
                )
                self._proposals[row] = proposal
            self._add_row(row, transaction, proposal, duplicate_id)

        invalid_count = len(transactions) - ready_count
        self._summary.setText(
            f"{len(transactions)} Umsätze eingelesen; "
            f"{ready_count - duplicate_count - duplicate_check_failures} "
            f"buchbar; {invalid_count} ungültig oder nicht abgewickelt; "
            f"{duplicate_count} bereits übernommen; "
            f"{duplicate_check_failures} Duplikatprüfungen fehlgeschlagen."
        )
        self._update_post_enabled()

    def _choose_file(self) -> None:
        self.start_import_assistant(profile=self._profile_combo.currentData())

    def _add_row(
        self,
        row: int,
        transaction: BankTransaction,
        proposal: BankBookingProposal | None,
        duplicate_id: object | None,
    ) -> None:
        selectable = proposal is not None and duplicate_id is None
        checkbox = QCheckBox()
        checkbox.setEnabled(selectable)
        checkbox.stateChanged.connect(lambda _state: self._update_post_enabled())
        check_holder = QWidget()
        check_layout = QHBoxLayout(check_holder)
        check_layout.setContentsMargins(0, 0, 0, 0)
        check_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        check_layout.addWidget(checkbox)
        self._table.setCellWidget(row, 0, check_holder)

        date_edit = QDateEdit(QDate(transaction.booking_date.year,
                                    transaction.booking_date.month,
                                    transaction.booking_date.day))
        date_edit.setDisplayFormat("dd.MM.yyyy")
        date_edit.setCalendarPopup(True)
        date_edit.setEnabled(selectable)
        self._table.setCellWidget(row, 1, date_edit)
        if proposal is not None:
            date_edit.dateChanged.connect(
                lambda value, item=proposal, row_index=row:
                self._edit_date(item, value, row_index)
            )

        self._set_text(row, 2, transaction.counterparty or "")
        self._set_text(row, 3, transaction.reference or "")
        self._set_text(row, 4, ("+" if transaction.amount > 0 else "") + format_german_amount(transaction.amount))
        self._set_text(row, 8, transaction.external_transaction_id)
        self._set_text(row, 9, transaction.transaction_status)
        self._set_text(row, 10, transaction.transaction_date.isoformat() if transaction.transaction_date else "")

        contra = AccountNumberEntry(self._accounts)
        contra.setPlaceholderText("Gegenkonto eingeben oder auswählen")
        _set_comfortable_minimum_height(contra)
        contra.setEnabled(selectable)
        account_name = QLabel()
        if proposal is not None and proposal.counter_lines:
            initial_account = proposal.counter_lines[0].account_number
            if initial_account is not None:
                contra.setText(initial_account)
                if contra.account is not None:
                    account_name.setText(account_name_with_role(contra.account))
        if proposal is not None:
            self._counter_entries[row] = contra
            self._counter_account_names[row] = account_name
            contra.textChanged.connect(
                lambda _text, item=proposal, entry=contra, row_index=row:
                self._edit_counter_account(item, entry, row_index)
            )
        split_button = QPushButton("Aufteilen …")
        _set_comfortable_minimum_height(split_button, minimum=30)
        split_button.setEnabled(selectable)
        if proposal is not None:
            split_button.clicked.connect(
                lambda _checked=False, item=proposal, row_index=row:
                self._edit_counter_lines(item, row_index)
            )
            self._counter_split_buttons[row] = split_button
        summary = QLabel()
        summary.setWordWrap(True)
        if proposal is not None:
            self._counter_summary_labels[row] = summary
        summary.setWordWrap(False)
        summary.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Fixed,
        )
        contra_layout = QVBoxLayout()
        contra_layout.setContentsMargins(2, 2, 2, 2)
        contra_layout.setSpacing(3)
        first_line_layout = QHBoxLayout()
        first_line_layout.setContentsMargins(0, 0, 0, 0)
        first_line_layout.setSpacing(6)
        account_layout = QHBoxLayout()
        account_layout.setContentsMargins(0, 0, 0, 0)
        account_layout.setSpacing(6)
        account_name.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred,
        )
        account_name.setToolTip(
            account_display_name(contra.account) if contra.account is not None else ""
        )
        account_layout.addWidget(contra)
        account_layout.addWidget(account_name, 1)
        account_holder = QWidget()
        account_holder.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Minimum,
        )
        account_holder.setLayout(account_layout)
        first_line_layout.addWidget(account_holder, 1)
        first_line_layout.addWidget(split_button)
        contra_layout.addLayout(first_line_layout)
        contra_layout.addWidget(summary)
        contra_holder = QWidget()
        contra_holder.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Minimum,
        )
        contra_holder.setLayout(contra_layout)
        self._table.setCellWidget(row, 5, contra_holder)

        description = QLineEdit(proposal.description if proposal is not None else "")
        description.setEnabled(selectable)
        self._table.setCellWidget(row, 6, description)
        if proposal is not None:
            description.textChanged.connect(
                lambda value, item=proposal, row_index=row:
                self._edit_description(item, value, row_index)
            )

        if duplicate_id is not None:
            reason = (
                f"Bereits übernommen (Buchung {duplicate_id})"
                if not str(duplicate_id).startswith("Prüfung fehlgeschlagen:")
                else str(duplicate_id)
            )
            self._row_blocked_reasons[row] = reason
        elif proposal is None:
            reason = f"Nicht abgewickelt (Status: {transaction.transaction_status})"
        else:
            reason = "Vorschlag prüfen"
        self._set_text(row, 7, reason)
        self._refresh_counter_display(row)
        self._refresh_row_status(row)
        required_height = contra_holder.sizeHint().height() + 6
        self._table.setRowHeight(
            row,
            max(60, required_height),
        )

    def _refresh_row_status(self, row: int) -> None:
        proposal = self._proposals.get(row)
        if proposal is None:
            return
        if row in self._row_blocked_reasons:
            self._set_text(row, 7, self._row_blocked_reasons[row])
            return
        reason = "; ".join(proposal.validation_errors) or "Bereit zur Übernahme"
        difference = abs(proposal.transaction.amount) - sum(
            (line.amount for line in proposal.counter_lines), Decimal("0.00")
        )
        if difference != Decimal("0.00"):
            reason += f" Aufteilungsdifferenz: {format_german_amount(difference)} €."
        account_error = self._counter_account_errors.get(row)
        if account_error:
            reason += f" {account_error}"
        if self._may_match_manual_booking(row):
            reason += "; mögliche manuelle Doppelbuchung prüfen"
        self._set_text(row, 7, reason)
        checkbox = self._checkbox(row)
        if checkbox is not None:
            checkbox.setEnabled(not proposal.validation_errors)
            if proposal.validation_errors:
                checkbox.setChecked(False)
        self._update_post_enabled()

    def _edit_counter_account(
        self, proposal: BankBookingProposal, entry: AccountNumberEntry, row: int
    ) -> None:
        account = entry.account
        account_number = account.number if account is not None else None
        name_label = self._counter_account_names[row]
        name_label.setText(
            account_name_with_role(account) if account is not None else ""
        )
        name_label.setToolTip(
            account_display_name(account) if account is not None else ""
        )
        self._counter_account_errors.pop(row, None)
        if account_number is None and entry.text().strip():
            self._counter_account_errors[row] = (
                f"Unbekannte Kontonummer: {entry.text().strip()}."
            )
        existing = proposal.counter_lines
        if existing:
            proposal.counter_lines = (
                CounterBookingLineProposal(account_number, existing[0].amount),
                *existing[1:],
            )
        else:
            proposal.counter_lines = (
                CounterBookingLineProposal(
                    account_number, abs(proposal.transaction.amount)
                ),
            )
        self._refresh_counter_display(row)
        self._refresh_row_status(row)

    def _edit_counter_lines(self, proposal: BankBookingProposal, row: int) -> None:
        dialog = CounterBookingLinesDialog(
            parent=self,
            bank_amount=proposal.transaction.amount,
            accounts=self._accounts,
            lines=proposal.counter_lines,
            amount_entry_factory=self._amount_entry_factory,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.counter_lines is None:
            return
        proposal.counter_lines = dialog.counter_lines
        entry = self._counter_entries[row]
        first_account = proposal.counter_lines[0].account_number
        entry.setText(first_account or "")
        self._edit_counter_account(proposal, entry, row)
        self._refresh_counter_display(row)
        self._refresh_row_status(row)

    def _refresh_counter_display(self, row: int) -> None:
        proposal = self._proposals.get(row)
        label = self._counter_summary_labels.get(row)
        if proposal is None or label is None:
            return
        total = sum((line.amount for line in proposal.counter_lines), Decimal("0.00"))
        difference = abs(proposal.transaction.amount) - total
        text = (
            f"{len(proposal.counter_lines)} Zeile(n); zugeordnet "
            f"{format_german_amount(total)} €; Rest {format_german_amount(difference)} €"
        )
        label.setText(text)
        label.setToolTip(text)

    def _edit_description(self, proposal: BankBookingProposal, value: str, row: int) -> None:
        proposal.description = value
        self._refresh_row_status(row)

    def _edit_date(self, proposal: BankBookingProposal, value: QDate, row: int) -> None:
        proposal.booking_date = date(value.year(), value.month(), value.day())
        self._refresh_row_status(row)

    def _may_match_manual_booking(self, row: int) -> bool:
        transaction = self._transactions[row]
        bank_account = self._bank_account_entry.account
        bank_number = bank_account.number if bank_account is not None else None
        if not bank_number:
            return False
        proposal = self._proposals.get(row)
        comparison_date = proposal.booking_date if proposal is not None else transaction.booking_date
        for booking in self._journal:
            if booking.booking_date != comparison_date:
                continue
            if any(
                line.account_number == bank_number
                and line.amount == abs(transaction.amount)
                and line.side is (
                    EntrySide.DEBIT if transaction.amount > 0 else EntrySide.CREDIT
                )
                for line in booking.lines
            ):
                return True
        return False

    def _bank_account_changed(self, *_args) -> None:
        account = self._bank_account_entry.account
        account_number = account.number if account is not None else None
        self._bank_account_name.setText(
            account_name_with_role(account) if account is not None else ""
        )
        value = self._bank_account_entry.text().strip()
        self._bank_account_error.setText(
            f"Unbekannte oder nicht zulässige Bankkontonummer: {value}."
            if value and account is None
            else ""
        )
        for row, proposal in self._proposals.items():
            proposal.bank_account_number = account_number
            self._refresh_row_status(row)

    def _confirm_selected(self) -> None:
        selected = [
            (row, self._proposals[row])
            for row in sorted(self._proposals)
            if (checkbox := self._checkbox(row)) is not None
            and checkbox.isChecked()
            and self._proposals[row].is_valid
        ]
        if not selected:
            return
        answer = QMessageBox.question(
            self,
            "Bankumsätze buchen",
            f"Sollen {len(selected)} ausgewählte Bankumsätze jetzt als Buchungen "
            "im Hauptbuch gespeichert werden?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        for row, proposal in selected:
            try:
                booking = self._post_proposal(proposal, confirmed=True)
            except Exception as exc:
                self._set_text(row, 7, f"Fehler: {exc}")
                checkbox = self._checkbox(row)
                if checkbox is not None:
                    checkbox.setChecked(False)
                    checkbox.setEnabled(False)
            else:
                self._success_count += 1
                self._set_text(row, 7, f"Übernommen (Buchung {booking.booking_id})")
                checkbox = self._checkbox(row)
                if checkbox is not None:
                    checkbox.setChecked(False)
                    checkbox.setEnabled(False)
                for column in (1, 5, 6):
                    widget = self._table.cellWidget(row, column)
                    if widget is not None:
                        widget.setEnabled(False)
        self._update_post_enabled()
        if self._success_count:
            QMessageBox.information(
                self,
                "Übernahme abgeschlossen",
                f"{self._success_count} Bankumsätze wurden erfolgreich übernommen. "
                "Fehler sind in der jeweiligen Tabellenzeile markiert.",
            )

    def _update_post_enabled(self) -> None:
        bank_selected = self._bank_account_entry.account is not None
        has_selected = any(
            (checkbox := self._checkbox(row)) is not None
            and checkbox.isChecked()
            and self._proposals[row].is_valid
            for row in self._proposals
        )
        self._post_button.setEnabled(bank_selected and has_selected)

    def _checkbox(self, row: int) -> QCheckBox | None:
        holder = self._table.cellWidget(row, 0)
        return holder.findChild(QCheckBox) if holder is not None else None

    def _set_text(self, row: int, column: int, text: str) -> None:
        item = QTableWidgetItem(text)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self._table.setItem(row, column, item)


def _parse_amount_entry(entry: QLineEdit) -> Decimal:
    """Liest mit der bestehenden Buchungsmaskenlogik als Decimal."""
    return BookingFrame._parse_amount(
        entry.text(),
        normalized=bool(entry.property("amountNormalized")),
    )
