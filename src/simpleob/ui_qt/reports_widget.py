"""PySide6-Oberfläche für die Buchhaltungsauswertungen."""

from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from simpleob.core.context import ApplicationContext
from simpleob.date_input import GermanDateEdit
from simpleob.domain.account import Account
from simpleob.domain.account_display import account_display_name
from simpleob.domain.entry_side import EntrySide
from simpleob.domain.person_account import PersonAccount
from simpleob.services.fiscal_year_workspace import FiscalYearWorkspace
from simpleob.services.pdf_reporting_service import PdfReportingService
from simpleob.ui_qt.person_account_reports_widget import PersonAccountReportsWidget
from simpleob.ui_qt.table_sorting import (
    SortValueTableWidgetItem,
    TableSortController,
)


class ReportsWidget(QWidget):
    """Stellt die Auswertungen des Geschäftsjahres bereit."""

    def __init__(
        self,
        *,
        context: ApplicationContext,
        workspace: FiscalYearWorkspace,
        accounts: tuple[Account, ...],
        opening_balance_account_number: str,
        pdf_reporting_service: PdfReportingService,
        parent: QWidget | None = None,
        person_accounts: tuple[PersonAccount, ...] = (),
    ) -> None:
        super().__init__(parent)

        self._context = context
        self._workspace = workspace
        self._accounts = accounts
        self._opening_balance_account_number = (
            opening_balance_account_number
        )
        self._pdf_reporting_service = pdf_reporting_service
        self._person_accounts = person_accounts

        self._current_trial_balance_report = None
        self._current_account_activity_reports = ()
        self._current_account_activity_start_date: date | None = None
        self._current_account_activity_end_date: date | None = None
        self._current_account_activity_include_opening_balance = True
        self._current_journal_report = None

        self._account_names = {
            account.number: account.name
            for account in accounts
        }

        self._create_ui()

    def update_accounts(
        self,
        *,
        accounts: tuple[Account, ...],
        opening_balance_account_number: str,
        person_accounts: tuple[PersonAccount, ...] | None = None,
    ) -> None:
        """Aktualisiert Kontennamen und Kontenauswahl der Auswertungen."""

        selected_numbers = set(self._selected_account_activity_numbers())
        self._accounts = accounts
        self._account_names = {
            account.number: account.name for account in accounts
        }
        self._opening_balance_account_number = opening_balance_account_number

        account_list = self._account_activity_account_list
        account_list.clear()
        for account in sorted(accounts, key=lambda account: account.number):
            item = QListWidgetItem(account_display_name(account))
            item.setData(Qt.ItemDataRole.UserRole, account.number)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked
                if account.number in selected_numbers
                else Qt.CheckState.Unchecked
            )
            account_list.addItem(item)

        if person_accounts is not None:
            self._person_accounts = person_accounts
            self._person_accounts_tab.update_person_accounts(
                person_accounts,
                opening_balance_account_number=opening_balance_account_number,
            )

        if self._current_trial_balance_report is not None:
            self._refresh_trial_balance()
        if self._current_account_activity_reports:
            self._refresh_account_activity()
        if self._current_journal_report is not None:
            self._refresh_journal()

    def refresh_person_account_reports(self) -> None:
        """Aktualisiert beide Personenkontenansichten aus dem Workspace."""

        self._person_accounts_tab.refresh()

    def _create_ui(self) -> None:
        """Erzeugt den Arbeitsbereich Auswertungen."""

        layout = QVBoxLayout(self)

        notebook = QTabWidget()
        layout.addWidget(notebook)

        self._trial_balance_tab = QWidget()
        self._account_activity_tab = QWidget()
        self._journal_tab = QWidget()
        self._person_accounts_tab = PersonAccountReportsWidget(
            context=self._context,
            workspace=self._workspace,
            person_accounts=self._person_accounts,
            opening_balance_account_number=self._opening_balance_account_number,
            parent=notebook,
        )

        notebook.addTab(
            self._trial_balance_tab,
            "Summen- und Saldenliste",
        )
        notebook.addTab(
            self._account_activity_tab,
            "Kontenauswertung",
        )
        notebook.addTab(
            self._journal_tab,
            "Journal",
        )
        notebook.addTab(
            self._person_accounts_tab,
            "Personenkonten",
        )

        self._create_trial_balance_tab()
        self._create_account_activity_tab()
        self._create_journal_tab()

    def _create_trial_balance_tab(self) -> None:
        """Erzeugt die Summen- und Saldenliste."""

        layout = QVBoxLayout(self._trial_balance_tab)

        title = QLabel("Summen- und Saldenliste")
        title.setStyleSheet(
            "font-size: 18px; font-weight: bold;"
        )
        layout.addWidget(title)

        layout.addWidget(
            QLabel(
                "Auswertung der Kontenbewegungen "
                "vor Jahresabschlussbuchungen."
            )
        )

        filter_layout = QHBoxLayout()

        filter_layout.addWidget(QLabel("Von:"))
        self._trial_balance_start_date = GermanDateEdit(
            value=self._context.fiscal_year.start_date
        )
        self._trial_balance_start_date.setMaximumWidth(110)
        filter_layout.addWidget(
            self._trial_balance_start_date
        )

        filter_layout.addWidget(QLabel("Bis:"))
        self._trial_balance_end_date = GermanDateEdit(
            value=self._context.fiscal_year.end_date
        )
        self._trial_balance_end_date.setMaximumWidth(110)
        filter_layout.addWidget(
            self._trial_balance_end_date
        )

        refresh_button = QPushButton("Aktualisieren")
        refresh_button.clicked.connect(
            self._refresh_trial_balance
        )
        filter_layout.addWidget(refresh_button)

        export_button = QPushButton("PDF exportieren")
        export_button.clicked.connect(
            self._export_trial_balance_pdf
        )
        filter_layout.addWidget(export_button)

        filter_layout.addStretch()
        layout.addLayout(filter_layout)

        self._trial_balance_table = QTableWidget()
        self._trial_balance_table.setColumnCount(8)
        self._trial_balance_table.setHorizontalHeaderLabels(
            (
                "Konto",
                "Bezeichnung",
                "Anfang Soll",
                "Anfang Haben",
                "Soll-Umsatz",
                "Haben-Umsatz",
                "Endsaldo Soll",
                "Endsaldo Haben",
            )
        )
        self._trial_balance_table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )
        self._trial_balance_table.setAlternatingRowColors(
            True
        )
        layout.addWidget(self._trial_balance_table)

        self._trial_balance_totals = QLabel()
        layout.addWidget(self._trial_balance_totals)

    def _refresh_trial_balance(self) -> None:
        """Aktualisiert die Summen- und Saldenliste."""

        try:
            start_date = self._trial_balance_start_date.date_value()
            end_date = self._trial_balance_end_date.date_value()

            report = self._workspace.build_trial_balance_report(
                start_date=start_date,
                end_date=end_date,
                opening_balance_account_number=(
                    self._opening_balance_account_number
                ),
            )
        except ValueError as exc:
            QMessageBox.critical(
                self,
                "Summen- und Saldenliste",
                str(exc),
            )
            return

        self._current_trial_balance_report = report

        self._trial_balance_start_date.set_date(start_date)
        self._trial_balance_end_date.set_date(end_date)

        self._trial_balance_table.setRowCount(
            len(report.rows)
        )

        for row_index, row in enumerate(
            sorted(report.rows, key=lambda report_row: int(report_row.account_number))
        ):
            values = (
                row.account_number,
                self._account_names.get(
                    row.account_number,
                    "Unbekanntes Konto",
                ),
                f"{row.opening_debit:.2f}",
                f"{row.opening_credit:.2f}",
                f"{row.debit_turnover:.2f}",
                f"{row.credit_turnover:.2f}",
                f"{row.closing_debit:.2f}",
                f"{row.closing_credit:.2f}",
            )

            for column, value in enumerate(values):
                self._trial_balance_table.setItem(
                    row_index,
                    column,
                    QTableWidgetItem(str(value)),
                )

        self._trial_balance_table.resizeColumnsToContents()

        self._trial_balance_totals.setText(
            "Summen: "
            f"Anfang Soll {report.opening_debit_total:.2f} · "
            f"Anfang Haben {report.opening_credit_total:.2f} · "
            f"Soll-Umsatz {report.debit_turnover_total:.2f} · "
            f"Haben-Umsatz {report.credit_turnover_total:.2f} · "
            f"Endsaldo Soll {report.closing_debit_total:.2f} · "
            f"Endsaldo Haben {report.closing_credit_total:.2f}"
        )

    def _create_account_activity_tab(self) -> None:
        """Erzeugt die Kontenauswertung."""

        layout = QVBoxLayout(self._account_activity_tab)

        title = QLabel("Kontenauswertung")
        title.setStyleSheet(
            "font-size: 18px; font-weight: bold;"
        )
        layout.addWidget(title)

        filter_layout = QHBoxLayout()

        filter_layout.addWidget(QLabel("Von:"))
        self._account_activity_start_date = GermanDateEdit(
            value=self._context.fiscal_year.start_date
        )
        self._account_activity_start_date.setMaximumWidth(110)
        filter_layout.addWidget(
            self._account_activity_start_date
        )

        filter_layout.addWidget(QLabel("Bis:"))
        self._account_activity_end_date = GermanDateEdit(
            value=self._context.fiscal_year.end_date
        )
        self._account_activity_end_date.setMaximumWidth(110)
        filter_layout.addWidget(
            self._account_activity_end_date
        )

        filter_layout.addWidget(QLabel("Darstellung:"))

        self._account_activity_mode = QComboBox()
        self._account_activity_mode.addItems(
            (
                "Kontoverlauf",
                "Zeitraumsaldo",
            )
        )
        self._account_activity_mode.setCurrentText(
            "Kontoverlauf"
        )
        self._account_activity_mode.setMaximumWidth(160)
        filter_layout.addWidget(
            self._account_activity_mode
        )

        refresh_button = QPushButton("Aktualisieren")
        refresh_button.clicked.connect(
            self._refresh_account_activity
        )
        filter_layout.addWidget(refresh_button)

        export_button = QPushButton("PDF exportieren")
        export_button.clicked.connect(
            self._export_account_activity_pdf
        )
        filter_layout.addWidget(export_button)

        filter_layout.addStretch()
        layout.addLayout(filter_layout)

        account_selection_layout = QHBoxLayout()
        account_label = QLabel("Konten auswählen:")
        account_label.setStyleSheet(
            "font-weight: bold;"
        )
        account_selection_layout.addWidget(account_label)
        self._account_activity_reset_button = QPushButton(
            "Auswahl zurücksetzen"
        )
        self._account_activity_reset_button.clicked.connect(
            self._reset_account_activity_selection
        )
        account_selection_layout.addWidget(
            self._account_activity_reset_button
        )
        account_selection_layout.addStretch()
        layout.addLayout(account_selection_layout)

        self._account_activity_account_list = QListWidget()
        self._account_activity_account_list.setMaximumHeight(180)

        for account in sorted(self._accounts, key=lambda account: account.number):
            item = QListWidgetItem(account_display_name(account))
            item.setData(
                Qt.ItemDataRole.UserRole,
                account.number,
            )
            item.setFlags(
                item.flags()
                | Qt.ItemFlag.ItemIsUserCheckable
            )
            item.setCheckState(
                Qt.CheckState.Unchecked
            )
            self._account_activity_account_list.addItem(item)

        layout.addWidget(
            self._account_activity_account_list
        )

        self._account_activity_table = QTableWidget()
        self._account_activity_table.setColumnCount(8)
        self._account_activity_table.setHorizontalHeaderLabels(
            (
                "Datum",
                "Beleg",
                "Konto",
                "Bezeichnung",
                "Buchungstext",
                "Soll",
                "Haben",
                "Saldo",
            )
        )
        self._account_activity_table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )
        self._account_activity_table.setAlternatingRowColors(
            True
        )
        layout.addWidget(self._account_activity_table)

        self._account_activity_balance_label = QLabel()
        self._account_activity_balance_label.setStyleSheet(
            "font-weight: bold;"
        )
        self._account_activity_balance_label.setAlignment(
            Qt.AlignmentFlag.AlignRight
        )
        layout.addWidget(
            self._account_activity_balance_label
        )

    def _selected_account_activity_numbers(
        self,
    ) -> tuple[str, ...]:
        """Liefert die angehakten Konten der Kontenauswertung."""

        account_numbers = []

        for index in range(
            self._account_activity_account_list.count()
        ):
            item = self._account_activity_account_list.item(index)

            if (
                item.checkState()
                != Qt.CheckState.Checked
            ):
                continue

            account_number = item.data(
                Qt.ItemDataRole.UserRole
            )

            if isinstance(account_number, str):
                account_numbers.append(account_number)

        return tuple(account_numbers)

    def _reset_account_activity_selection(self) -> None:
        """Wählt in der Kontenauswertung kein Konto mehr aus."""

        for index in range(self._account_activity_account_list.count()):
            self._account_activity_account_list.item(index).setCheckState(
                Qt.CheckState.Unchecked
            )

    def _refresh_account_activity(self) -> None:
        """Aktualisiert die gefilterte Kontenauswertung."""

        try:
            start_date = self._account_activity_start_date.date_value()
            end_date = self._account_activity_end_date.date_value()

            if end_date < start_date:
                raise ValueError(
                    "'Bis' darf nicht vor 'Von' liegen."
                )

            account_numbers = (
                self._selected_account_activity_numbers()
            )

            include_opening_balance = (
                self._account_activity_mode.currentText()
                == "Kontoverlauf"
            )

            if not account_numbers:
                self._current_account_activity_reports = ()
                self._current_account_activity_start_date = start_date
                self._current_account_activity_end_date = end_date
                self._current_account_activity_include_opening_balance = (
                    include_opening_balance
                )
                self._account_activity_start_date.set_date(start_date)
                self._account_activity_end_date.set_date(end_date)
                self._account_activity_table.setRowCount(0)
                self._account_activity_balance_label.clear()
                return

            statements = tuple(
                self._workspace.build_account_activity_report(
                    account_number=account_number,
                    start_date=start_date,
                    end_date=end_date,
                    include_opening_balance=(
                        include_opening_balance
                    ),
                )
                for account_number in account_numbers
            )

        except ValueError as exc:
            QMessageBox.critical(
                self,
                "Kontenauswertung",
                str(exc),
            )
            return

        self._current_account_activity_reports = statements
        self._current_account_activity_start_date = start_date
        self._current_account_activity_end_date = end_date
        self._current_account_activity_include_opening_balance = (
            include_opening_balance
        )

        self._account_activity_start_date.set_date(start_date)
        self._account_activity_end_date.set_date(end_date)

        rows = []

        for statement in statements:
            account_name = self._account_names.get(
                statement.account_number,
                "Unbekanntes Konto",
            )

            for line in statement.lines:
                rows.append(
                    (
                        line.booking_date.strftime("%d.%m.%Y"),
                        line.voucher_no,
                        statement.account_number,
                        account_name,
                        line.description,
                        f"{line.debit:.2f}",
                        f"{line.credit:.2f}",
                        f"{line.running_balance:.2f}",
                    )
                )

        self._account_activity_table.setRowCount(
            len(rows)
        )

        for row_index, values in enumerate(rows):
            for column, value in enumerate(values):
                self._account_activity_table.setItem(
                    row_index,
                    column,
                    QTableWidgetItem(str(value)),
                )

        self._account_activity_table.resizeColumnsToContents()

        balances = []

        for statement in statements:
            account_name = self._account_names.get(
                statement.account_number,
                "Unbekanntes Konto",
            )

            balances.append(
                f"{statement.account_number} "
                f"{account_name}: "
                f"{statement.ending_balance:.2f}"
            )

        balance_title = (
            "Endsalden: "
            if include_opening_balance
            else "Zeitraumssalden: "
        )

        self._account_activity_balance_label.setText(
            balance_title
            + " · ".join(balances)
        )

    def _create_journal_tab(self) -> None:
        """Erzeugt die Journalauswertung."""

        layout = QVBoxLayout(self._journal_tab)

        title = QLabel("Journal")
        title.setStyleSheet(
            "font-size: 18px; font-weight: bold;"
        )
        layout.addWidget(title)

        filter_layout = QHBoxLayout()

        filter_layout.addWidget(QLabel("Von:"))
        self._journal_start_date = GermanDateEdit(
            value=self._context.fiscal_year.start_date
        )
        self._journal_start_date.setMaximumWidth(110)
        filter_layout.addWidget(self._journal_start_date)

        filter_layout.addWidget(QLabel("Bis:"))
        self._journal_end_date = GermanDateEdit(
            value=self._context.fiscal_year.end_date
        )
        self._journal_end_date.setMaximumWidth(110)
        filter_layout.addWidget(self._journal_end_date)

        refresh_button = QPushButton("Aktualisieren")
        refresh_button.clicked.connect(
            self._refresh_journal
        )
        filter_layout.addWidget(refresh_button)

        export_button = QPushButton("PDF exportieren")
        export_button.clicked.connect(
            self._export_journal_pdf
        )
        filter_layout.addWidget(export_button)

        filter_layout.addStretch()
        layout.addLayout(filter_layout)

        self._journal_table = QTableWidget()
        self._journal_table.setColumnCount(8)
        self._journal_table.setHorizontalHeaderLabels(
            (
                "Nr.",
                "Datum",
                "Beleg",
                "Buchungstext",
                "Konto",
                "Bezeichnung",
                "S/H",
                "Betrag",
            )
        )
        self._journal_table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )
        self._journal_table.setAlternatingRowColors(True)
        self._journal_sort_controller = TableSortController(
            self._journal_table,
            columns=(1, 4),
        )
        layout.addWidget(self._journal_table)

    def _refresh_journal(self) -> None:
        """Aktualisiert die gefilterte Journalauswertung."""

        try:
            start_date = self._journal_start_date.date_value()
            end_date = self._journal_end_date.date_value()

            report = self._workspace.build_journal_report(
                start_date=start_date,
                end_date=end_date,
            )
        except ValueError as exc:
            QMessageBox.critical(
                self,
                "Journal",
                str(exc),
            )
            return

        self._current_journal_report = report

        self._journal_start_date.set_date(start_date)
        self._journal_end_date.set_date(end_date)

        self._journal_table.setRowCount(
            len(report.lines)
        )

        for row_index, line in enumerate(report.lines):
            values = (
                line.booking_number,
                line.booking_date.strftime("%d.%m.%Y"),
                line.voucher_no,
                line.description,
                line.account_number,
                self._account_names.get(
                    line.account_number,
                    "Unbekanntes Konto",
                ),
                (
                    "S"
                    if line.side is EntrySide.DEBIT
                    else "H"
                ),
                f"{line.amount:.2f}",
            )

            for column, value in enumerate(values):
                item = (
                    SortValueTableWidgetItem(
                        str(value),
                        sort_value=(
                            line.booking_date
                            if column == 1
                            else int(line.account_number)
                        ),
                    )
                    if column in (1, 4)
                    else QTableWidgetItem(str(value))
                )
                self._journal_table.setItem(
                    row_index,
                    column,
                    item,
                )

        self._journal_table.resizeColumnsToContents()
        self._journal_sort_controller.sort_current()

    def _select_pdf_target(
        self,
        *,
        title: str,
        initial_file: str,
    ) -> Path | None:
        """Wählt eine PDF-Zieldatei."""

        filename, _ = QFileDialog.getSaveFileName(
            self,
            title,
            initial_file,
            "PDF-Dateien (*.pdf);;Alle Dateien (*)",
        )

        if not filename:
            return None

        return Path(filename)

    def _export_trial_balance_pdf(self) -> None:
        """Exportiert die Summen- und Saldenliste."""

        report = self._current_trial_balance_report

        if report is None:
            QMessageBox.warning(
                self,
                "Summen- und Saldenliste",
                "Bitte aktualisieren Sie zuerst die Auswertung.",
            )
            return

        target = self._select_pdf_target(
            title="Summen- und Saldenliste als PDF exportieren",
            initial_file="Summen-und-Saldenliste.pdf",
        )

        if target is None:
            return

        try:
            exported_path = (
                self._pdf_reporting_service.export_trial_balance(
                    report=report,
                    account_names=self._account_names,
                    company_name=self._context.company.name,
                    target=target,
                )
            )
        except OSError as exc:
            QMessageBox.critical(
                self,
                "Summen- und Saldenliste konnte "
                "nicht exportiert werden",
                str(exc),
            )
            return

        self._show_export_success(
            "Summen- und Saldenliste",
            exported_path,
        )

    def _export_account_activity_pdf(self) -> None:
        """Exportiert die Kontenauswertung."""

        if (
            not self._current_account_activity_reports
            or self._current_account_activity_start_date is None
            or self._current_account_activity_end_date is None
        ):
            QMessageBox.warning(
                self,
                "Kontenauswertung",
                "Bitte aktualisieren Sie zuerst die Auswertung.",
            )
            return

        target = self._select_pdf_target(
            title="Kontenauswertung als PDF exportieren",
            initial_file="Kontenauswertung.pdf",
        )

        if target is None:
            return

        try:
            exported_path = (
                self._pdf_reporting_service.export_account_activity(
                    reports=self._current_account_activity_reports,
                    account_names=self._account_names,
                    company_name=self._context.company.name,
                    start_date=(
                        self._current_account_activity_start_date
                    ),
                    end_date=(
                        self._current_account_activity_end_date
                    ),
                    target=target,
                    include_opening_balance=(
                        self._current_account_activity_include_opening_balance
                    ),
                )
            )
        except OSError as exc:
            QMessageBox.critical(
                self,
                "Kontenauswertung konnte nicht exportiert werden",
                str(exc),
            )
            return

        self._show_export_success(
            "Kontenauswertung",
            exported_path,
        )

    def _export_journal_pdf(self) -> None:
        """Exportiert die Journalauswertung."""

        report = self._current_journal_report

        if report is None:
            QMessageBox.warning(
                self,
                "Journal",
                "Bitte aktualisieren Sie zuerst die Auswertung.",
            )
            return

        target = self._select_pdf_target(
            title="Journal als PDF exportieren",
            initial_file="Journal.pdf",
        )

        if target is None:
            return

        try:
            exported_path = (
                self._pdf_reporting_service.export_journal(
                    report=report,
                    account_names=self._account_names,
                    company_name=self._context.company.name,
                    target=target,
                )
            )
        except OSError as exc:
            QMessageBox.critical(
                self,
                "Journal konnte nicht exportiert werden",
                str(exc),
            )
            return

        self._show_export_success(
            "Journal",
            exported_path,
        )

    def _show_export_success(
        self,
        title: str,
        exported_path: Path,
    ) -> None:
        """Meldet einen erfolgreichen PDF-Export."""

        QMessageBox.information(
            self,
            title,
            "PDF erfolgreich exportiert.\n\n"
            f"{exported_path}",
        )
