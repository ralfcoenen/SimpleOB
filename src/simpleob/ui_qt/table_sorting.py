"""Kleine Hilfen für semantische Sortierung von Qt-Tabellen."""

from collections.abc import Iterable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTableWidget, QTableWidgetItem

SORT_VALUE_ROLE = int(Qt.ItemDataRole.UserRole) + 1
BOOKING_ID_ROLE = int(Qt.ItemDataRole.UserRole) + 2


class SortValueTableWidgetItem(QTableWidgetItem):
    """Sortiert nach einem optionalen Wert statt nach dem Anzeigetext."""

    def __init__(self, text: str, *, sort_value: object | None = None) -> None:
        super().__init__(text)
        if sort_value is not None:
            self.setData(SORT_VALUE_ROLE, sort_value)

    def __lt__(self, other: QTableWidgetItem) -> bool:
        own_value = self.data(SORT_VALUE_ROLE)
        other_value = other.data(SORT_VALUE_ROLE)
        if own_value is not None and other_value is not None:
            return own_value < other_value
        return super().__lt__(other)


class TableSortController:
    """Erlaubt gezielte Klicksortierung auf ausgewählten Spalten."""

    def __init__(
        self,
        table: QTableWidget,
        *,
        columns: Iterable[int],
    ) -> None:
        self._table = table
        self._columns = frozenset(columns)
        self._column: int | None = None
        self._order = Qt.SortOrder.AscendingOrder

        table.setSortingEnabled(False)
        header = table.horizontalHeader()
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(True)
        header.setSortIndicator(-1, self._order)
        header.sectionClicked.connect(self._sort_clicked)

    def _sort_clicked(self, column: int) -> None:
        if column not in self._columns:
            return

        if column == self._column:
            self._order = (
                Qt.SortOrder.DescendingOrder
                if self._order == Qt.SortOrder.AscendingOrder
                else Qt.SortOrder.AscendingOrder
            )
        else:
            self._column = column
            self._order = Qt.SortOrder.AscendingOrder

        self._apply_sort()

    def sort_current(self) -> None:
        """Wendet die zuletzt gewählte Sortierung nach einer Aktualisierung an."""

        if self._column is not None:
            self._apply_sort()

    def _apply_sort(self) -> None:
        assert self._column is not None
        self._table.sortItems(self._column, self._order)
        self._table.horizontalHeader().setSortIndicator(
            self._column,
            self._order,
        )
