from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from PySide6.QtWidgets import QApplication, QMainWindow

from simpleob.services.pdf_reporting_service import (
    BalanceSheetPdfPresentation,
)
from simpleob.ui_qt import main_window

_APP = QApplication.instance() or QApplication([])


def test_balance_sheet_pdf_presentation_dialog_defaults_to_cumulated(
    monkeypatch,
):
    window = QMainWindow()
    captured = {}

    def select_item(*args):
        captured["args"] = args
        return "Kumulierte Bilanz", True

    monkeypatch.setattr(main_window.QInputDialog, "getItem", select_item)

    presentation = main_window.MainWindow._select_balance_sheet_pdf_presentation(
        window
    )

    assert presentation is BalanceSheetPdfPresentation.CUMULATED
    assert captured["args"][3] == (
        "Kumulierte Bilanz",
        "Kontenbasierte Bilanz",
    )
    assert captured["args"][4] == 0
    window.close()


def test_cancelled_balance_sheet_pdf_selection_does_not_export(monkeypatch):
    window = QMainWindow()
    window._current_balance_sheet = object()
    window._select_balance_sheet_pdf_presentation = lambda: None
    window._pdf_reporting_service = Mock()
    file_dialog = Mock()
    monkeypatch.setattr(
        main_window.QFileDialog, "getSaveFileName", file_dialog
    )

    main_window.MainWindow._export_balance_sheet_pdf(window)

    file_dialog.assert_not_called()
    window._pdf_reporting_service.export_balance_sheet.assert_not_called()
    window.close()


def test_selected_account_based_presentation_is_passed_to_pdf_service(
    monkeypatch,
):
    window = QMainWindow()
    target = Path("Bilanz.pdf")
    window._current_balance_sheet = object()
    window._context = SimpleNamespace(
        company=SimpleNamespace(name="Test UG"),
        fiscal_year=SimpleNamespace(display_name="2026"),
    )
    window._pdf_reporting_service = Mock()
    window._pdf_reporting_service.export_balance_sheet.return_value = target
    monkeypatch.setattr(
        main_window.QInputDialog,
        "getItem",
        lambda *_args: ("Kontenbasierte Bilanz", True),
    )
    monkeypatch.setattr(
        main_window.QFileDialog,
        "getSaveFileName",
        lambda *_args: (str(target), "PDF-Dateien (*.pdf)"),
    )
    monkeypatch.setattr(main_window.QMessageBox, "information", lambda *_args: None)

    window._select_balance_sheet_pdf_presentation = lambda: (
        main_window.MainWindow._select_balance_sheet_pdf_presentation(window)
    )
    main_window.MainWindow._export_balance_sheet_pdf(window)

    assert (
        window._pdf_reporting_service.export_balance_sheet.call_args.kwargs[
            "presentation"
        ]
        is BalanceSheetPdfPresentation.ACCOUNT_BASED
    )
    window.close()
