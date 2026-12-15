"""Editierbare Kontonummerneingabe mit gemeinsamer Präfix-Vervollständigung."""

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QFontMetrics, QKeyEvent
from PySide6.QtWidgets import (
    QApplication,
    QCompleter,
    QLineEdit,
    QToolButton,
    QWidgetAction,
)

from simpleob.domain.account import Account
from simpleob.domain.account_display import account_display_name


def account_number_sort_key(account_number: str) -> tuple[int, int, str, str]:
    """Sortiert Ziffernfolgen numerisch; andere Nummern folgen deterministisch."""

    if account_number.isascii() and account_number.isdigit():
        normalized = account_number.lstrip("0") or "0"
        return (0, len(normalized), normalized, account_number)
    return (1, 0, account_number.casefold(), account_number)


def unique_accounts_by_number(accounts: tuple[Account, ...]) -> tuple[Account, ...]:
    """Deduped Konten nach Nummer; Rollenmetadaten ergänzen einfache Einträge."""

    unique: dict[str, Account] = {}
    for account in accounts:
        existing = unique.get(account.number)
        if (
            existing is None
            or account.person_account_role is not None
        ):
            unique[account.number] = account
    return tuple(
        sorted(
            unique.values(),
            key=lambda account: account_number_sort_key(account.number),
        )
    )


def resolve_account(accounts: tuple[Account, ...], value: str) -> Account | None:
    """Löst Kontonummern sicher und bestehende Kontonamen-Suchen eindeutig auf."""

    normalized = value.strip()
    if not normalized:
        return None

    display_matches = tuple(
        account
        for account in accounts
        if account_display_name(account) == normalized
    )
    if len(display_matches) == 1:
        return display_matches[0]

    number_matches = tuple(
        account for account in accounts if account.number == normalized
    )
    if len(number_matches) == 1:
        return number_matches[0]

    # Eine unvollständige oder unbekannte Ziffernfolge darf nicht versehentlich
    # auf das einzige Konto zeigen, dessen Nummer sie nur teilweise enthält.
    if normalized.isdigit():
        return None

    search_value = normalized.casefold()
    text_matches = tuple(
        account
        for account in accounts
        if search_value in account_display_name(account).casefold()
    )
    return text_matches[0] if len(text_matches) == 1 else None


class AccountNumberEntry(QLineEdit):
    """Editierbares Kontonummernfeld mit nach Nummernpräfix gefilterten Vorschlägen."""

    def __init__(
        self,
        accounts: tuple[Account, ...],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._accounts: tuple[Account, ...] = ()
        self._dropdown_action = QWidgetAction(self)
        self._dropdown_button = QToolButton(self)
        self._dropdown_button.setArrowType(Qt.ArrowType.DownArrow)
        self._dropdown_button.setAutoRaise(True)
        self._dropdown_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._dropdown_button.setToolTip("Kontenliste öffnen")
        self._dropdown_button.setAccessibleName("Alle Konten anzeigen")
        self._dropdown_action.setDefaultWidget(self._dropdown_button)
        self.addAction(
            self._dropdown_action,
            QLineEdit.ActionPosition.TrailingPosition,
        )
        self._dropdown_button.clicked.connect(self.show_account_list)
        self.set_accounts(accounts)

    @property
    def account(self) -> Account | None:
        """Liefert nur ein eindeutig erkanntes Konto."""

        return resolve_account(self._accounts, self.text())

    def set_accounts(self, accounts: tuple[Account, ...]) -> None:
        """Aktualisiert Vorschläge, ohne Texteingabe oder Cursor zu verändern."""

        self._accounts = unique_accounts_by_number(accounts)
        names = tuple(account_display_name(account) for account in self._accounts)
        completer = QCompleter(names, self)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchStartsWith)
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        completer.setMaxVisibleItems(12)
        self._configure_popup(completer, names)
        completer.activated.connect(self._accept_completion)
        completer.popup().installEventFilter(self)
        completer.popup().viewport().installEventFilter(self)
        self.setCompleter(completer)

    def _accept_completion(self, text: str) -> None:
        account = resolve_account(self._accounts, text)
        if account is not None:
            self.setText(account.number)
            QTimer.singleShot(
                0,
                lambda number=account.number, selected=account:
                self.setText(number)
                if self.account == selected and self.text() != number
                else None,
            )

    def show_account_list(self) -> None:
        """Öffnet die vollständige oder passend gefilterte Kontenliste."""

        completer = self.completer()
        if completer is None:
            return
        completer.setCompletionPrefix(self.text())
        completer.complete(self.cursorRect())

    def keyPressEvent(self, event: QKeyEvent) -> None:
        completer = self.completer()
        popup_visible = completer is not None and completer.popup().isVisible()
        if popup_visible and event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            self._move_popup_selection(
                1 if event.key() == Qt.Key.Key_Down else -1
            )
            event.accept()
            return
        if popup_visible and event.key() in (
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
        ):
            self._activate_popup_selection()
            event.accept()
            return
        if popup_visible and event.key() == Qt.Key.Key_Escape:
            completer.popup().hide()
            event.accept()
            return
        if event.key() == Qt.Key.Key_F4 or (
            event.key() == Qt.Key.Key_Down
            and not popup_visible
            and (
                not self.text()
                or event.modifiers() & Qt.KeyboardModifier.AltModifier
            )
        ):
            self.show_account_list()
            event.accept()
            return
        super().keyPressEvent(event)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        completer = self.completer()
        if (
            completer is not None
            and watched in (completer.popup(), completer.popup().viewport())
            and event.type() == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
        ):
            if event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                self._move_popup_selection(
                    1 if event.key() == Qt.Key.Key_Down else -1
                )
                return True
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._activate_popup_selection()
                return True
            if event.key() == Qt.Key.Key_Escape:
                completer.popup().hide()
                self.setFocus(Qt.FocusReason.OtherFocusReason)
                return True
        return super().eventFilter(watched, event)

    def _move_popup_selection(self, step: int) -> None:
        completer = self.completer()
        model = completer.completionModel()
        count = model.rowCount()
        if count == 0:
            return
        current_row = completer.popup().currentIndex().row()
        if current_row < 0:
            row = 0 if step > 0 else count - 1
        else:
            row = (current_row + step) % count
        completer.popup().setCurrentIndex(model.index(row, 0))

    def _activate_popup_selection(self) -> None:
        completer = self.completer()
        model = completer.completionModel()
        index = completer.popup().currentIndex()
        if not index.isValid() and model.rowCount():
            index = model.index(0, 0)
        text = index.data() if index.isValid() else None
        completer.popup().hide()
        if isinstance(text, str):
            completer.activated.emit(text)
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def _configure_popup(
        self,
        completer: QCompleter,
        names: tuple[str, ...],
    ) -> None:
        popup = completer.popup()
        metrics = QFontMetrics(popup.font())
        scrollbar_width = popup.verticalScrollBar().sizeHint().width()
        desired_width = max(
            450,
            max((metrics.horizontalAdvance(name) for name in names), default=0)
            + scrollbar_width
            + popup.frameWidth() * 2
            + 16,
        )
        screen = self.screen() or QApplication.primaryScreen()
        if screen is not None:
            available_width = max(1, screen.availableGeometry().width() - 4)
            desired_width = min(desired_width, available_width)
            popup.setMaximumWidth(available_width)
        popup.setMinimumWidth(desired_width)
        popup.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        popup.setTextElideMode(Qt.TextElideMode.ElideNone)
