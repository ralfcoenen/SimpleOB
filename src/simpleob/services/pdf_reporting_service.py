"""PDF-Ausgabe für Buchhaltungsberichte."""

from collections.abc import Callable, Mapping, Sequence
from datetime import date
from decimal import Decimal
from enum import Enum
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from simpleob.accounting.balance_sheet import BalanceSheet
from simpleob.accounting.financial_statement_position import (
    FinancialStatementPosition,
)
from simpleob.accounting.income_statement import IncomeStatement
from simpleob.domain.bvv_evaluation import BvvEvaluation
from simpleob.domain.balance_sheet_account_contribution import (
    BalanceSheetAccountContribution,
)
from simpleob.domain.balance_sheet_presentation_contribution import (
    BalanceSheetPresentationContribution,
)
from simpleob.domain.entry_side import EntrySide
from simpleob.domain.money import ZERO
from simpleob.domain.profit_appropriation_annual_data import (
    ProfitAppropriationAnnualData,
)
from simpleob.reporting.account_activity_report import (
    AccountActivityReport,
)
from simpleob.reporting.journal_report import JournalReport
from simpleob.reporting.trial_balance_report import TrialBalanceReport
from simpleob.services.e_bilanz_preparation_service import (
    EBilanzPreparationResult,
)
from simpleob.services.fixed_asset_schedule_service import (
    FixedAssetSchedulePosition,
)
from simpleob.services.profit_appropriation_presentation_service import (
    ProfitAppropriationPresentationService,
)
from simpleob.services.uncovered_equity_deficit_presentation_service import (
    UncoveredEquityDeficitPresentationService,
)


class BalanceSheetPdfPresentation(str, Enum):
    """Darstellungsart für den HGB-Bilanz-PDF-Export."""

    CUMULATED = "cumulated"
    ACCOUNT_BASED = "account_based"


class PdfReportingService:
    """Exportiert vorhandene Buchhaltungsberichte als PDF."""

    def export_balance_sheet(
        self,
        *,
        balance_sheet: BalanceSheet,
        company_name: str,
        fiscal_year_name: str,
        target: Path,
        presentation: BalanceSheetPdfPresentation = (
            BalanceSheetPdfPresentation.CUMULATED
        ),
    ) -> Path:
        """Exportiert eine Bilanz."""

        rows: list[list[str]] = [
            ["Position", "Aktiva", "Passiva"],
        ]
        keep_row_pairs: list[tuple[int, int]] = []

        if presentation is BalanceSheetPdfPresentation.CUMULATED:
            self._append_balance_sheet_rows(
                rows=rows,
                position=balance_sheet.assets,
                balance_sheet=balance_sheet,
                side="assets",
            )
            self._append_balance_sheet_rows(
                rows=rows,
                position=balance_sheet.liabilities,
                balance_sheet=balance_sheet,
                side="liabilities",
            )
        elif presentation is BalanceSheetPdfPresentation.ACCOUNT_BASED:
            self._append_account_based_balance_sheet_rows(
                rows=rows,
                position=balance_sheet.assets,
                balance_sheet=balance_sheet,
                side="assets",
                keep_row_pairs=keep_row_pairs,
            )
            self._append_account_based_balance_sheet_rows(
                rows=rows,
                position=balance_sheet.liabilities,
                balance_sheet=balance_sheet,
                side="liabilities",
                keep_row_pairs=keep_row_pairs,
            )
        else:
            raise ValueError(
                f"Unbekannte Bilanz-PDF-Darstellung: {presentation!r}"
            )

        rows.append(
            [
                "Summe",
                self._format_amount(
                    balance_sheet.amount_for(
                        balance_sheet.assets
                    )
                ),
                self._format_amount(
                    balance_sheet.amount_for(
                        balance_sheet.liabilities
                    )
                ),
            ]
        )

        return self._build_pdf(
            target=target,
            title="Bilanz nach § 266 HGB",
            company_name=company_name,
            period_text=(
                f"Geschäftsjahr: {fiscal_year_name}"
            ),
            rows=rows,
            column_widths=(
                110 * mm,
                35 * mm,
                35 * mm,
            ),
            wrap_first_column=(
                presentation is BalanceSheetPdfPresentation.ACCOUNT_BASED
            ),
            keep_row_pairs=tuple(keep_row_pairs),
        )

    def export_income_statement(
        self,
        *,
        income_statement: IncomeStatement,
        net_income: Decimal,
        company_name: str,
        fiscal_year_name: str,
        target: Path,
        appropriation_data: ProfitAppropriationAnnualData | None = None,
        previous_carryforward: Decimal = ZERO,
    ) -> Path:
        """Exportiert eine Gewinn- und Verlustrechnung."""

        rows: list[list[str]] = [
            ["Position", "Betrag"],
        ]

        for position in (
            income_statement.income_statement.children
        ):
            self._append_statement_rows(
                rows=rows,
                position=position,
                amount_for=income_statement.amount_for,
            )

        if net_income > ZERO:
            result_name = "Jahresüberschuss"
        elif net_income < ZERO:
            result_name = "Jahresfehlbetrag"
        else:
            result_name = "Ergebnis"

        rows.append(
            [
                result_name,
                self._format_amount(net_income),
            ]
        )

        if appropriation_data is not None:
            remaining = (
                ProfitAppropriationPresentationService
                .remaining_balance_profit_loss(
                    net_income=net_income,
                    previous_carryforward=previous_carryforward,
                    data=appropriation_data,
                )
            )
            rows.extend(
                (
                    ["", ""],
                    ["Ergebnisverwendung", ""],
                    [result_name, self._format_amount(net_income)],
                    [
                        "Gewinn-/Verlustvortrag aus Vorjahr",
                        self._format_amount(previous_carryforward),
                    ],
                    [
                        "Zuführung gesetzliche Rücklage",
                        self._format_amount(
                            -appropriation_data.statutory_reserve_addition
                        ),
                    ],
                    [
                        "Zuführung andere Gewinnrücklagen",
                        self._format_amount(
                            -appropriation_data.other_revenue_reserves_addition
                        ),
                    ],
                    [
                        "Auflösung gesetzliche Rücklage",
                        self._format_amount(
                            appropriation_data.statutory_reserve_release
                        ),
                    ],
                    [
                        "Auflösung anderer Gewinnrücklagen",
                        self._format_amount(
                            appropriation_data.other_revenue_reserves_release
                        ),
                    ],
                    [
                        "Ausschüttung",
                        self._format_amount(-appropriation_data.distribution),
                    ],
                    [
                        "Neuer Gewinn-/Verlustvortrag",
                        self._format_amount(
                            appropriation_data.profit_loss_carryforward
                        ),
                    ],
                    [
                        "Bilanzgewinn/Bilanzverlust",
                        self._format_amount(remaining),
                    ],
                )
            )

        return self._build_pdf(
            target=target,
            title=(
                "Gewinn- und Verlustrechnung "
                "nach § 275 HGB"
            ),
            company_name=company_name,
            period_text=(
                f"Geschäftsjahr: {fiscal_year_name}"
            ),
            rows=rows,
            column_widths=(
                145 * mm,
                35 * mm,
            ),
        )

    def export_trial_balance(
        self,
        *,
        report: TrialBalanceReport,
        account_names: Mapping[str, str],
        company_name: str,
        target: Path,
    ) -> Path:
        """Exportiert eine Summen- und Saldenliste."""

        rows: list[list[str]] = [
            [
                "Konto",
                "Bezeichnung",
                "AB Soll",
                "AB Haben",
                "Umsatz Soll",
                "Umsatz Haben",
                "Saldo Soll",
                "Saldo Haben",
            ],
        ]

        for row in report.rows:
            rows.append(
                [
                    row.account_number,
                    account_names.get(
                        row.account_number,
                        "",
                    ),
                    self._format_amount(
                        row.opening_debit
                    ),
                    self._format_amount(
                        row.opening_credit
                    ),
                    self._format_amount(
                        row.debit_turnover
                    ),
                    self._format_amount(
                        row.credit_turnover
                    ),
                    self._format_amount(
                        row.closing_debit
                    ),
                    self._format_amount(
                        row.closing_credit
                    ),
                ]
            )

        rows.append(
            [
                "",
                "Summe",
                self._format_amount(
                    report.opening_debit_total
                ),
                self._format_amount(
                    report.opening_credit_total
                ),
                self._format_amount(
                    report.debit_turnover_total
                ),
                self._format_amount(
                    report.credit_turnover_total
                ),
                self._format_amount(
                    report.closing_debit_total
                ),
                self._format_amount(
                    report.closing_credit_total
                ),
            ]
        )

        return self._build_pdf(
            target=target,
            title="Summen- und Saldenliste",
            company_name=company_name,
            period_text=self._format_period(
                report.start_date,
                report.end_date,
            ),
            rows=rows,
            column_widths=(
                20 * mm,
                48 * mm,
                25 * mm,
                25 * mm,
                28 * mm,
                28 * mm,
                25 * mm,
                25 * mm,
            ),
            landscape_page=True,
        )

    def export_account_activity(
        self,
        *,
        reports: Sequence[AccountActivityReport],
        account_names: Mapping[str, str],
        company_name: str,
        start_date: date,
        end_date: date,
        target: Path,
        include_opening_balance: bool = True,
    ) -> Path:
        """Exportiert eine Kontenauswertung."""

        rows: list[list[object]] = [
            [
                "Datum",
                "Beleg",
                "Konto",
                "Bezeichnung / Buchungstext",
                "Soll",
                "Haben",
                "Saldo",
            ],
        ]

        text_style = ParagraphStyle(
            "AccountActivityText",
            fontName="Helvetica",
            fontSize=8,
            leading=10,
            wordWrap="LTR",
        )

        for report in reports:
            account_name = account_names.get(
                report.account_number,
                "",
            )

            for line in report.lines:
                description = line.description

                if account_name:
                    description = (
                        f"{account_name} – {description}"
                        if description
                        else account_name
                    )

                rows.append(
                    [
                        line.booking_date.strftime(
                            "%d.%m.%Y"
                        ),
                        line.voucher_no,
                        report.account_number,
                        Paragraph(
                            description,
                            text_style,
                        ),
                        self._format_amount(
                            line.debit
                        ),
                        self._format_amount(
                            line.credit
                        ),
                        self._format_amount(
                            line.running_balance
                        ),
                    ]
                )

        balance_title = (
            "Endsaldo"
            if include_opening_balance
            else "Zeitraumssaldo"
        )

        balance_lines = tuple(
            (
                f"{balance_title} "
                f"{report.account_number}"
                + (
                    f" – {account_names[report.account_number]}"
                    if account_names.get(report.account_number)
                    else ""
                )
                + ": "
                + self._format_amount(
                    report.ending_balance
                )
            )
            for report in reports
        )

        return self._build_pdf(
            target=target,
            title="Kontenauswertung",
            company_name=company_name,
            period_text=(
                self._format_period(
                    start_date,
                    end_date,
                )
                + (
                    " · Kontoverlauf"
                    if include_opening_balance
                    else " · Zeitraumsaldo"
                )
            ),
            rows=rows,
            column_widths=(
                24 * mm,
                24 * mm,
                20 * mm,
                90 * mm,
                28 * mm,
                28 * mm,
                30 * mm,
            ),
            landscape_page=True,
            summary_lines=balance_lines,
            bold_last_row=False,
        )

    def export_fixed_asset_schedule(
        self,
        *,
        positions: Sequence[FixedAssetSchedulePosition],
        position_names: Mapping[str, str],
        company_name: str,
        fiscal_year_name: str,
        target: Path,
    ) -> Path:
        """Exportiert einen Anlagenspiegel als PDF."""

        rows = [
            [
                "Position",
                "AHK Anfang",
                "Zugänge",
                "Abgänge",
                "AHK Ende",
                "AfA Anfang",
                "AfA lfd. Jahr",
                "AfA Abgänge",
                "AfA Ende",
                "Buchwert Ende",
            ],
        ]

        position_style = ParagraphStyle(
            "FixedAssetPosition",
            fontName="Helvetica",
            fontSize=8,
            leading=10,
        )

        for position in positions:
            position_name = position_names.get(
                position.position_code,
                position.position_code,
            )

            rows.append(
                [
                    Paragraph(
                        position_name,
                        position_style,
                    ),
                    self._format_amount(
                        position.acquisition_cost_beginning
                    ),
                    self._format_amount(
                        position.additions
                    ),
                    self._format_amount(
                        position.disposals
                    ),
                    self._format_amount(
                        position.acquisition_cost_ending
                    ),
                    self._format_amount(
                        position.accumulated_depreciation_beginning
                    ),
                    self._format_amount(
                        position.depreciation_current_year
                    ),
                    self._format_amount(
                        position.depreciation_disposals
                    ),
                    self._format_amount(
                        position.accumulated_depreciation_ending
                    ),
                    self._format_amount(
                        position.carrying_amount_ending
                    ),
                ]
            )

        rows.append(
            [
                "Summe",
                self._format_amount(
                    sum(
                        (
                            position.acquisition_cost_beginning
                            for position in positions
                        ),
                        ZERO,
                    )
                ),
                self._format_amount(
                    sum(
                        (
                            position.additions
                            for position in positions
                        ),
                        ZERO,
                    )
                ),
                self._format_amount(
                    sum(
                        (
                            position.disposals
                            for position in positions
                        ),
                        ZERO,
                    )
                ),
                self._format_amount(
                    sum(
                        (
                            position.acquisition_cost_ending
                            for position in positions
                        ),
                        ZERO,
                    )
                ),
                self._format_amount(
                    sum(
                        (
                            position.accumulated_depreciation_beginning
                            for position in positions
                        ),
                        ZERO,
                    )
                ),
                self._format_amount(
                    sum(
                        (
                            position.depreciation_current_year
                            for position in positions
                        ),
                        ZERO,
                    )
                ),
                self._format_amount(
                    sum(
                        (
                            position.depreciation_disposals
                            for position in positions
                        ),
                        ZERO,
                    )
                ),
                self._format_amount(
                    sum(
                        (
                            position.accumulated_depreciation_ending
                            for position in positions
                        ),
                        ZERO,
                    )
                ),
                self._format_amount(
                    sum(
                        (
                            position.carrying_amount_ending
                            for position in positions
                        ),
                        ZERO,
                    )
                ),
            ]
        )

        return self._build_pdf(
            target=target,
            title="Anlagenspiegel",
            company_name=company_name,
            period_text=(
                f"Geschäftsjahr: {fiscal_year_name}"
            ),
            rows=rows,
            column_widths=(
                55 * mm,
                23.5 * mm,
                23.5 * mm,
                23.5 * mm,
                23.5 * mm,
                23.5 * mm,
                23.5 * mm,
                23.5 * mm,
                23.5 * mm,
                23.5 * mm,
            ),
            landscape_page=True,
        )

    def export_bvv(
        self,
        *,
        evaluation: BvvEvaluation,
        company_name: str,
        fiscal_year_name: str,
        target: Path,
    ) -> Path:
        """Exportiert den Betriebsvermögensvergleich als PDF."""

        rows = [
            [
                "Position",
                "Betrag",
            ],
            [
                "HGB-Eigenkapital",
                self._format_amount(
                    evaluation.current_hgb_equity
                ),
            ],
            [
                "Buchwertabweichung aus steuerlicher AfA",
                self._format_amount(
                    evaluation.current_book_value_difference
                ),
            ],
            [
                "Steuerliches Betriebsvermögen Ende",
                self._format_amount(
                    evaluation.current_tax_equity
                ),
            ],
            [
                "HGB-Eigenkapital zu Jahresbeginn",
                self._format_amount(
                    evaluation.previous_hgb_equity
                ),
            ],
            [
                "Buchwertabweichung zu Jahresbeginn",
                self._format_amount(
                    evaluation.previous_book_value_difference
                ),
            ],
            [
                "Steuerliches Betriebsvermögen Vorjahr",
                self._format_amount(
                    evaluation.previous_tax_equity
                ),
            ],
            [
                "Veränderung des Betriebsvermögens",
                self._format_amount(
                    evaluation.change_in_tax_equity
                ),
            ],
            [
                "− gebuchte Einlagen",
                self._format_amount(
                    evaluation.contribution
                ),
            ],
            [
                "+ gebuchte Entnahmen / Ausschüttungen",
                self._format_amount(
                    evaluation.withdrawal_distribution
                ),
            ],
            [
                "Steuerlicher Gewinn / Verlust",
                self._format_amount(
                    evaluation.profit_loss
                ),
            ],
        ]

        return self._build_pdf(
            target=target,
            title="Betriebsvermögensvergleich",
            company_name=company_name,
            period_text=(
                f"Geschäftsjahr: {fiscal_year_name}"
            ),
            rows=rows,
            column_widths=(
                145 * mm,
                35 * mm,
            ),
            summary_lines=(
                "Alle Werte wurden aus der Buchführung ermittelt.",
            ),
        )

    def export_e_bilanz(
        self,
        *,
        preparation: EBilanzPreparationResult,
        company_name: str,
        fiscal_year_name: str,
        target: Path,
        fixed_asset_schedule: Sequence[
            FixedAssetSchedulePosition
        ] = (),
        fixed_asset_position_names: Mapping[str, str] | None = None,
    ) -> Path:
        """Exportiert die aufbereiteten E-Bilanz-Abschlusswerte als PDF."""

        balance_sheet = UncoveredEquityDeficitPresentationService.apply(
            preparation.balance_sheet
        )

        target = Path(target)

        if target.suffix.lower() != ".pdf":
            target = target.with_suffix(".pdf")

        document = BaseDocTemplate(
            str(target),
            pagesize=A4,
            leftMargin=15 * mm,
            rightMargin=15 * mm,
            topMargin=18 * mm,
            bottomMargin=18 * mm,
            title=(
                "E-Bilanz – Bilanz und "
                "Gewinn- und Verlustrechnung"
            ),
            author="SimpleOB",
        )

        frame = Frame(
            document.leftMargin,
            document.bottomMargin,
            document.width,
            document.height,
            id="e-bilanz",
        )

        landscape_page_size = landscape(A4)

        landscape_frame = Frame(
            document.leftMargin,
            document.bottomMargin,
            (
                landscape_page_size[0]
                - document.leftMargin
                - document.rightMargin
            ),
            (
                landscape_page_size[1]
                - document.topMargin
                - document.bottomMargin
            ),
            id="e-bilanz-anlagenspiegel",
        )

        document.addPageTemplates(
            [
                PageTemplate(
                    id="e-bilanz",
                    pagesize=A4,
                    frames=(frame,),
                    onPage=self._draw_page_footer,
                ),
                PageTemplate(
                    id="e-bilanz-anlagenspiegel",
                    pagesize=landscape_page_size,
                    frames=(landscape_frame,),
                    onPage=self._draw_page_footer,
                ),
            ]
        )

        styles = getSampleStyleSheet()

        title_style = ParagraphStyle(
            "EBilanzTitle",
            parent=styles["Heading1"],
            alignment=TA_CENTER,
            spaceAfter=6,
        )

        section_style = ParagraphStyle(
            "EBilanzSection",
            parent=styles["Heading2"],
            spaceBefore=8,
            spaceAfter=5,
        )

        story = [
            Paragraph(
                company_name,
                styles["Heading2"],
            ),
            Paragraph(
                (
                    "E-Bilanz – Bilanz und "
                    "Gewinn- und Verlustrechnung"
                ),
                title_style,
            ),
            Paragraph(
                "Taxonomie 6.9",
                title_style,
            ),
            Paragraph(
                f"Geschäftsjahr: {fiscal_year_name}",
                styles["Normal"],
            ),
            Paragraph(
                f"Erstellt am {date.today():%d.%m.%Y}",
                styles["Normal"],
            ),
            Spacer(
                1,
                8 * mm,
            ),
        ]

        balance_rows: list[list[str]] = [
            ["Position", "Aktiva", "Passiva"],
        ]

        self._append_balance_sheet_rows(
            rows=balance_rows,
            position=balance_sheet.assets,
            balance_sheet=balance_sheet,
            side="assets",
        )

        self._append_balance_sheet_rows(
            rows=balance_rows,
            position=balance_sheet.liabilities,
            balance_sheet=balance_sheet,
            side="liabilities",
        )

        balance_rows.append(
            [
                "Summe",
                self._format_amount(
                    balance_sheet.amount_for(
                        balance_sheet.assets
                    )
                ),
                self._format_amount(
                    balance_sheet.amount_for(
                        balance_sheet.liabilities
                    )
                ),
            ]
        )

        story.append(
            Paragraph(
                "Bilanz",
                section_style,
            )
        )

        balance_table = Table(
            balance_rows,
            colWidths=(
                110 * mm,
                35 * mm,
                35 * mm,
            ),
            repeatRows=1,
            hAlign="LEFT",
        )

        balance_table.setStyle(
            TableStyle(
                [
                    (
                        "BACKGROUND",
                        (0, 0),
                        (-1, 0),
                        colors.lightgrey,
                    ),
                    (
                        "FONTNAME",
                        (0, 0),
                        (-1, 0),
                        "Helvetica-Bold",
                    ),
                    (
                        "FONTNAME",
                        (0, -1),
                        (-1, -1),
                        "Helvetica-Bold",
                    ),
                    (
                        "GRID",
                        (0, 0),
                        (-1, -1),
                        0.25,
                        colors.grey,
                    ),
                    (
                        "VALIGN",
                        (0, 0),
                        (-1, -1),
                        "TOP",
                    ),
                    (
                        "ALIGN",
                        (1, 1),
                        (-1, -1),
                        "RIGHT",
                    ),
                    (
                        "FONTSIZE",
                        (0, 0),
                        (-1, -1),
                        8,
                    ),
                ]
            )
        )

        story.append(balance_table)
        story.append(
            Spacer(
                1,
                8 * mm,
            )
        )

        income_rows: list[list[str]] = [
            ["Position", "Betrag"],
        ]

        for position in (
            preparation.income_statement
            .income_statement.children
        ):
            self._append_statement_rows(
                rows=income_rows,
                position=position,
                amount_for=(
                    preparation.income_statement.amount_for
                ),
            )

        income_result = preparation.net_income

        income_rows.append(
            [
                (
                    "Jahresüberschuss"
                    if income_result >= ZERO
                    else "Jahresfehlbetrag"
                ),
                self._format_amount(
                    abs(income_result)
                ),
            ]
        )

        story.append(
            Paragraph(
                "Gewinn- und Verlustrechnung",
                section_style,
            )
        )

        income_table = Table(
            income_rows,
            colWidths=(
                145 * mm,
                35 * mm,
            ),
            repeatRows=1,
            hAlign="LEFT",
        )

        income_table.setStyle(
            TableStyle(
                [
                    (
                        "BACKGROUND",
                        (0, 0),
                        (-1, 0),
                        colors.lightgrey,
                    ),
                    (
                        "FONTNAME",
                        (0, 0),
                        (-1, 0),
                        "Helvetica-Bold",
                    ),
                    (
                        "FONTNAME",
                        (0, -1),
                        (-1, -1),
                        "Helvetica-Bold",
                    ),
                    (
                        "GRID",
                        (0, 0),
                        (-1, -1),
                        0.25,
                        colors.grey,
                    ),
                    (
                        "VALIGN",
                        (0, 0),
                        (-1, -1),
                        "TOP",
                    ),
                    (
                        "ALIGN",
                        (1, 1),
                        (-1, -1),
                        "RIGHT",
                    ),
                    (
                        "FONTSIZE",
                        (0, 0),
                        (-1, -1),
                        8,
                    ),
                ]
            )
        )

        story.append(income_table)

        if fixed_asset_schedule:
            position_names = (
                fixed_asset_position_names
                if fixed_asset_position_names is not None
                else {}
            )

            position_style = ParagraphStyle(
                "EBilanzFixedAssetPosition",
                fontName="Helvetica",
                fontSize=8,
                leading=10,
            )

            fixed_asset_rows = [
                [
                    "Position",
                    "AHK Anfang",
                    "Zugänge",
                    "Abgänge",
                    "AHK Ende",
                    "AfA Anfang",
                    "AfA lfd. Jahr",
                    "AfA Abgänge",
                    "AfA Ende",
                    "Buchwert Ende",
                ],
            ]

            for position in fixed_asset_schedule:
                position_name = position_names.get(
                    position.position_code,
                    position.position_code,
                )

                fixed_asset_rows.append(
                    [
                        Paragraph(
                            position_name,
                            position_style,
                        ),
                        self._format_amount(
                            position.acquisition_cost_beginning
                        ),
                        self._format_amount(
                            position.additions
                        ),
                        self._format_amount(
                            position.disposals
                        ),
                        self._format_amount(
                            position.acquisition_cost_ending
                        ),
                        self._format_amount(
                            position.accumulated_depreciation_beginning
                        ),
                        self._format_amount(
                            position.depreciation_current_year
                        ),
                        self._format_amount(
                            position.depreciation_disposals
                        ),
                        self._format_amount(
                            position.accumulated_depreciation_ending
                        ),
                        self._format_amount(
                            position.carrying_amount_ending
                        ),
                    ]
                )

            fixed_asset_rows.append(
                [
                    "Summe",
                    self._format_amount(
                        sum(
                            (
                                position.acquisition_cost_beginning
                                for position in fixed_asset_schedule
                            ),
                            ZERO,
                        )
                    ),
                    self._format_amount(
                        sum(
                            (
                                position.additions
                                for position in fixed_asset_schedule
                            ),
                            ZERO,
                        )
                    ),
                    self._format_amount(
                        sum(
                            (
                                position.disposals
                                for position in fixed_asset_schedule
                            ),
                            ZERO,
                        )
                    ),
                    self._format_amount(
                        sum(
                            (
                                position.acquisition_cost_ending
                                for position in fixed_asset_schedule
                            ),
                            ZERO,
                        )
                    ),
                    self._format_amount(
                        sum(
                            (
                                position.accumulated_depreciation_beginning
                                for position in fixed_asset_schedule
                            ),
                            ZERO,
                        )
                    ),
                    self._format_amount(
                        sum(
                            (
                                position.depreciation_current_year
                                for position in fixed_asset_schedule
                            ),
                            ZERO,
                        )
                    ),
                    self._format_amount(
                        sum(
                            (
                                position.depreciation_disposals
                                for position in fixed_asset_schedule
                            ),
                            ZERO,
                        )
                    ),
                    self._format_amount(
                        sum(
                            (
                                position.accumulated_depreciation_ending
                                for position in fixed_asset_schedule
                            ),
                            ZERO,
                        )
                    ),
                    self._format_amount(
                        sum(
                            (
                                position.carrying_amount_ending
                                for position in fixed_asset_schedule
                            ),
                            ZERO,
                        )
                    ),
                ]
            )

            fixed_asset_table = Table(
                fixed_asset_rows,
                colWidths=(
                    55 * mm,
                    23.5 * mm,
                    23.5 * mm,
                    23.5 * mm,
                    23.5 * mm,
                    23.5 * mm,
                    23.5 * mm,
                    23.5 * mm,
                    23.5 * mm,
                    23.5 * mm,
                ),
                repeatRows=1,
                hAlign="LEFT",
            )

            fixed_asset_table.setStyle(
                TableStyle(
                    [
                        (
                            "BACKGROUND",
                            (0, 0),
                            (-1, 0),
                            colors.lightgrey,
                        ),
                        (
                            "FONTNAME",
                            (0, 0),
                            (-1, 0),
                            "Helvetica-Bold",
                        ),
                        (
                            "FONTNAME",
                            (0, -1),
                            (-1, -1),
                            "Helvetica-Bold",
                        ),
                        (
                            "GRID",
                            (0, 0),
                            (-1, -1),
                            0.25,
                            colors.grey,
                        ),
                        (
                            "VALIGN",
                            (0, 0),
                            (-1, -1),
                            "TOP",
                        ),
                        (
                            "ALIGN",
                            (1, 1),
                            (-1, -1),
                            "RIGHT",
                        ),
                        (
                            "FONTSIZE",
                            (0, 0),
                            (-1, -1),
                            8,
                        ),
                    ]
                )
            )

            story.append(
                NextPageTemplate(
                    "e-bilanz-anlagenspiegel"
                )
            )
            story.append(PageBreak())
            story.append(
                Paragraph(
                    "Anlagenspiegel",
                    title_style,
                )
            )
            story.append(
                Paragraph(
                    f"Geschäftsjahr: {fiscal_year_name}",
                    styles["Normal"],
                )
            )
            story.append(
                Spacer(
                    1,
                    6 * mm,
                )
            )
            story.append(fixed_asset_table)

        document.build(story)

        return target

    def _build_pdf(
        self,
        *,
        target: Path,
        title: str,
        company_name: str,
        period_text: str,
        rows: list[list[str]],
        column_widths: tuple[float, ...],
        landscape_page: bool = False,
        summary_lines: tuple[str, ...] = (),
        bold_last_row: bool = True,
        wrap_first_column: bool = False,
        keep_row_pairs: tuple[tuple[int, int], ...] = (),
    ) -> Path:
        """Schreibt einen tabellarischen Bericht als PDF."""

        target = Path(target)

        if target.suffix.lower() != ".pdf":
            target = target.with_suffix(".pdf")

        page_size = (
            landscape(A4)
            if landscape_page
            else A4
        )

        document = BaseDocTemplate(
            str(target),
            pagesize=page_size,
            leftMargin=15 * mm,
            rightMargin=15 * mm,
            topMargin=18 * mm,
            bottomMargin=18 * mm,
            title=title,
            author="OpenBilanz",
        )

        frame = Frame(
            document.leftMargin,
            document.bottomMargin,
            document.width,
            document.height,
            id="report",
        )

        document.addPageTemplates(
            [
                PageTemplate(
                    id="report",
                    frames=(frame,),
                    onPage=self._draw_page_footer,
                )
            ]
        )

        styles = getSampleStyleSheet()

        title_style = ParagraphStyle(
            "ReportTitle",
            parent=styles["Heading1"],
            alignment=TA_CENTER,
            spaceAfter=6,
        )

        story = [
            Paragraph(
                company_name,
                styles["Heading2"],
            ),
            Paragraph(
                title,
                title_style,
            ),
            Paragraph(
                period_text,
                styles["Normal"],
            ),
            Paragraph(
                f"Erstellt am {date.today():%d.%m.%Y}",
                styles["Normal"],
            ),
            Spacer(
                1,
                8 * mm,
            ),
        ]

        table_rows: list[list[str | Paragraph]] = rows
        if wrap_first_column:
            cell_style = ParagraphStyle(
                "BalanceSheetCell",
                parent=styles["Normal"],
                fontName="Helvetica",
                fontSize=8,
                leading=9,
            )
            header_cell_style = ParagraphStyle(
                "BalanceSheetHeaderCell",
                parent=cell_style,
                fontName="Helvetica-Bold",
            )
            last_row_style = ParagraphStyle(
                "BalanceSheetLastCell",
                parent=cell_style,
                fontName="Helvetica-Bold",
            )
            table_rows = []
            for index, row in enumerate(rows):
                cells = list(row)
                label = cells[0]
                indentation = len(label) - len(label.lstrip(" "))
                label_markup = (
                    "&nbsp;" * indentation
                    + escape(label[indentation:])
                )
                if index == 0:
                    style = header_cell_style
                elif bold_last_row and index == len(rows) - 1:
                    style = last_row_style
                else:
                    style = cell_style
                cells[0] = Paragraph(label_markup, style)
                table_rows.append(cells)

        table = Table(
            table_rows,
            colWidths=column_widths,
            repeatRows=1,
            splitByRow=1,
            hAlign="LEFT",
        )

        table_style = [
            (
                "BACKGROUND",
                (0, 0),
                (-1, 0),
                colors.lightgrey,
            ),
            (
                "FONTNAME",
                (0, 0),
                (-1, 0),
                "Helvetica-Bold",
            ),
            (
                "GRID",
                (0, 0),
                (-1, -1),
                0.25,
                colors.grey,
            ),
            (
                "VALIGN",
                (0, 0),
                (-1, -1),
                "TOP",
            ),
            (
                "ALIGN",
                (1, 1),
                (-1, -1),
                "RIGHT",
            ),
            (
                "FONTSIZE",
                (0, 0),
                (-1, -1),
                8,
            ),
            (
                "BOTTOMPADDING",
                (0, 0),
                (-1, 0),
                5,
            ),
        ]
        if wrap_first_column:
            table_style.extend(
                ("NOSPLIT", (0, first_row), (-1, last_row))
                for first_row, last_row in keep_row_pairs
            )
        table.setStyle(
            TableStyle(table_style)
        )

        if bold_last_row:
            table.setStyle(
                TableStyle(
                    [
                        (
                            "FONTNAME",
                            (0, -1),
                            (-1, -1),
                            "Helvetica-Bold",
                        ),
                    ]
                )
            )

        story.append(table)

        if summary_lines:
            summary_style = ParagraphStyle(
                "ReportSummary",
                parent=styles["Normal"],
                fontName="Helvetica-Bold",
                spaceBefore=2,
                spaceAfter=2,
            )

            story.append(
                Spacer(
                    1,
                    5 * mm,
                )
            )

            for summary_line in summary_lines:
                story.append(
                    Paragraph(
                        summary_line,
                        summary_style,
                    )
                )

        document.build(story)

        return target

    def _append_balance_sheet_rows(
        self,
        *,
        rows: list[list[str]],
        position: FinancialStatementPosition,
        balance_sheet: BalanceSheet,
        side: str,
        depth: int = 0,
    ) -> None:
        """Fügt belegte Bilanzpositionen rekursiv hinzu."""

        amount = balance_sheet.amount_for(
            position
        )

        if not balance_sheet.has_nonzero_amount_in_subtree(position):
            return

        label = (
            f"{'  ' * depth}"
            f"{position.name}"
        )

        if side == "assets":
            rows.append(
                [
                    label,
                    self._format_amount(amount),
                    "",
                ]
            )
        else:
            rows.append(
                [
                    label,
                    "",
                    self._format_amount(amount),
                ]
            )

        for child in position.children:
            self._append_balance_sheet_rows(
                rows=rows,
                position=child,
                balance_sheet=balance_sheet,
                side=side,
                depth=depth + 1,
            )

    def _append_account_based_balance_sheet_rows(
        self,
        *,
        rows: list[list[str]],
        position: FinancialStatementPosition,
        balance_sheet: BalanceSheet,
        side: str,
        keep_row_pairs: list[tuple[int, int]],
        depth: int = 0,
    ) -> None:
        """Fügt HGB-Positionen und zugehörige Beiträge hinzu."""

        account_contributions_by_code: dict[
            str, list[BalanceSheetAccountContribution]
        ] = {}
        for contribution in balance_sheet.account_contributions:
            account_contributions_by_code.setdefault(
                contribution.position.code, []
            ).append(contribution)

        presentation_contributions_by_code: dict[
            str, list[BalanceSheetPresentationContribution]
        ] = {}
        for contribution in balance_sheet.presentation_contributions:
            presentation_contributions_by_code.setdefault(
                contribution.position.code, []
            ).append(contribution)

        self._append_account_based_position_rows(
            rows=rows,
            position=position,
            balance_sheet=balance_sheet,
            side=side,
            account_contributions_by_code=account_contributions_by_code,
            presentation_contributions_by_code=(
                presentation_contributions_by_code
            ),
            keep_row_pairs=keep_row_pairs,
            depth=depth,
        )

    def _append_account_based_position_rows(
        self,
        *,
        rows: list[list[str]],
        position: FinancialStatementPosition,
        balance_sheet: BalanceSheet,
        side: str,
        account_contributions_by_code: dict[
            str, list[BalanceSheetAccountContribution]
        ],
        presentation_contributions_by_code: dict[
            str, list[BalanceSheetPresentationContribution]
        ],
        keep_row_pairs: list[tuple[int, int]],
        depth: int,
    ) -> None:
        if (
            not balance_sheet.has_nonzero_amount_in_subtree(position)
            and not self._has_nonzero_contribution_in_subtree(
                position,
                account_contributions_by_code,
                presentation_contributions_by_code,
            )
        ):
            return

        amount = balance_sheet.amount_for(position)
        label = f"{'  ' * depth}{position.name}"
        if side == "assets":
            rows.append([label, self._format_amount(amount), ""])
        else:
            rows.append([label, "", self._format_amount(amount)])
        position_row_index = len(rows) - 1

        contribution_indent = "  " * (depth + 1)
        for contribution in sorted(
            account_contributions_by_code.get(position.code, ()),
            key=lambda item: item.account_number,
        ):
            if contribution.amount == ZERO:
                continue
            label = (
                f"{contribution_indent}{contribution.account_number} "
                f"{contribution.account_description}"
            )
            amount_text = self._format_amount(contribution.amount)
            assets_amount = amount_text if side == "assets" else ""
            liabilities_amount = amount_text if side == "liabilities" else ""
            rows.append([label, assets_amount, liabilities_amount])

        for contribution in presentation_contributions_by_code.get(
            position.code, ()
        ):
            if contribution.amount == ZERO:
                continue
            label = (
                f"{contribution_indent}[Rechnerisch] "
                f"{contribution.description}"
            )
            amount_text = self._format_amount(contribution.amount)
            assets_amount = amount_text if side == "assets" else ""
            liabilities_amount = amount_text if side == "liabilities" else ""
            rows.append([label, assets_amount, liabilities_amount])

        if len(rows) > position_row_index + 1:
            keep_row_pairs.append((position_row_index, position_row_index + 1))

        for child in position.children:
            self._append_account_based_position_rows(
                rows=rows,
                position=child,
                balance_sheet=balance_sheet,
                side=side,
                account_contributions_by_code=account_contributions_by_code,
                presentation_contributions_by_code=(
                    presentation_contributions_by_code
                ),
                keep_row_pairs=keep_row_pairs,
                depth=depth + 1,
            )

    @classmethod
    def _has_nonzero_contribution_in_subtree(
        cls,
        position: FinancialStatementPosition,
        account_contributions_by_code: dict[
            str, list[BalanceSheetAccountContribution]
        ],
        presentation_contributions_by_code: dict[
            str, list[BalanceSheetPresentationContribution]
        ],
    ) -> bool:
        if any(
            contribution.amount != ZERO
            for contribution in account_contributions_by_code.get(
                position.code, ()
            )
        ) or any(
            contribution.amount != ZERO
            for contribution in presentation_contributions_by_code.get(
                position.code, ()
            )
        ):
            return True
        return any(
            cls._has_nonzero_contribution_in_subtree(
                child,
                account_contributions_by_code,
                presentation_contributions_by_code,
            )
            for child in position.children
        )

    def _append_statement_rows(
        self,
        *,
        rows: list[list[str]],
        position: FinancialStatementPosition,
        amount_for: Callable[
            [FinancialStatementPosition],
            Decimal,
        ],
        depth: int = 0,
    ) -> None:
        """Fügt belegte GuV-Positionen rekursiv hinzu."""

        amount = amount_for(position)

        if amount == ZERO:
            return

        rows.append(
            [
                (
                    f"{'  ' * depth}"
                    f"{position.name}"
                ),
                self._format_amount(amount),
            ]
        )

        for child in position.children:
            self._append_statement_rows(
                rows=rows,
                position=child,
                amount_for=amount_for,
                depth=depth + 1,
            )

    @staticmethod
    def _draw_page_footer(
        canvas: object,
        document: BaseDocTemplate,
    ) -> None:
        """Zeichnet die Seitennummer."""

        canvas.saveState()
        canvas.setFont(
            "Helvetica",
            8,
        )
        canvas.drawRightString(
            document.pagesize[0] - 15 * mm,
            10 * mm,
            f"Seite {document.page}",
        )
        canvas.restoreState()

    @staticmethod
    def _format_period(
        start_date: date,
        end_date: date,
    ) -> str:
        """Formatiert einen Berichtszeitraum."""

        return (
            f"Zeitraum: {start_date:%d.%m.%Y} – "
            f"{end_date:%d.%m.%Y}"
        )

    @staticmethod
    def _format_amount(
        amount: Decimal,
    ) -> str:
        """Formatiert einen Geldbetrag deutsch."""

        formatted = f"{amount:,.2f}"

        return (
            formatted
            .replace(",", "X")
            .replace(".", ",")
            .replace("X", ".")
        )

    def export_journal(
        self,
        *,
        report: JournalReport,
        account_names: Mapping[str, str],
        company_name: str,
        target: Path,
    ) -> Path:
        """Exportiert ein Journal als PDF."""

        rows: list[list[object]] = [
            [
                "Nr.",
                "Datum",
                "Beleg",
                "Buchungstext",
                "Konto",
                "Bezeichnung",
                "S/H",
                "Betrag",
            ],
        ]

        text_style = ParagraphStyle(
            "JournalText",
            fontName="Helvetica",
            fontSize=8,
            leading=10,
            wordWrap="LTR",
        )

        for line in report.lines:
            rows.append(
                [
                    str(line.booking_number),
                    line.booking_date.strftime("%d.%m.%Y"),
                    line.voucher_no,
                    Paragraph(
                        line.description,
                        text_style,
                    ),
                    line.account_number,
                    Paragraph(
                        account_names.get(
                            line.account_number,
                            "",
                        ),
                        text_style,
                    ),
                    (
                        "S"
                        if line.side is EntrySide.DEBIT
                        else "H"
                    ),
                    self._format_amount(line.amount),
                ]
            )

        return self._build_pdf(
            target=target,
            title="Journal",
            company_name=company_name,
            period_text=self._format_period(
                report.start_date,
                report.end_date,
            ),
            rows=rows,
            column_widths=(
                12 * mm,
                24 * mm,
                24 * mm,
                60 * mm,
                20 * mm,
                60 * mm,
                15 * mm,
                30 * mm,
            ),
            landscape_page=True,
        )
