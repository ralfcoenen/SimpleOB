from datetime import date
from decimal import Decimal
from uuid import uuid4

from simpleob.domain.booking import Booking
from simpleob.domain.booking_line import BookingLine
from simpleob.domain.booking_type import BookingType
from simpleob.domain.entry_side import EntrySide
from simpleob.domain.journal import Journal
from simpleob.services.reporting_service import ReportingService

_START_DATE = date(2026, 1, 1)
_END_DATE = date(2026, 12, 31)


def _line(account_number: str, side: EntrySide, amount: str) -> BookingLine:
    return BookingLine(account_number, side, Decimal(amount))


def _report(journal: Journal):
    return ReportingService().account_activity_report(
        journal=journal,
        account_number="1200",
        start_date=_START_DATE,
        end_date=_END_DATE,
    )


def test_simple_activity_line_contains_its_single_counter_account() -> None:
    booking = Booking(
        booking_date=date(2026, 3, 10),
        lines=(
            _line("1200", EntrySide.DEBIT, "100.00"),
            _line("8400", EntrySide.CREDIT, "100.00"),
        ),
    )
    journal = Journal()
    journal.add(booking)

    report = _report(journal)
    line = report.lines[0]

    assert line.booking_id == booking.booking_id
    assert line.counter_account_numbers == ("8400",)
    assert line.debit == Decimal("100.00")
    assert line.credit == Decimal("0.00")
    assert line.running_balance == Decimal("100.00")
    assert report.opening_balance == Decimal("0.00")
    assert report.ending_balance == Decimal("100.00")


def test_split_counter_accounts_are_unique_and_numerically_sorted() -> None:
    booking = Booking(
        booking_date=date(2026, 3, 11),
        lines=(
            _line("1200", EntrySide.DEBIT, "100.00"),
            _line("10", EntrySide.CREDIT, "25.00"),
            _line("2", EntrySide.CREDIT, "25.00"),
            _line("10", EntrySide.CREDIT, "25.00"),
            _line("100", EntrySide.CREDIT, "25.00"),
        ),
    )
    journal = Journal()
    journal.add(booking)

    report = _report(journal)
    line = report.lines[0]

    assert line.counter_account_numbers == ("2", "10", "100")
    assert line.debit == Decimal("100.00")
    assert line.credit == Decimal("0.00")
    assert line.running_balance == Decimal("100.00")
    assert report.ending_balance == Decimal("100.00")


def test_counter_accounts_follow_booking_id_not_journal_row_order() -> None:
    later_booking = Booking(
        booking_id=uuid4(),
        booking_date=date(2026, 4, 2),
        lines=(
            _line("1200", EntrySide.DEBIT, "30.00"),
            _line("10", EntrySide.CREDIT, "30.00"),
        ),
    )
    earlier_booking = Booking(
        booking_id=uuid4(),
        booking_date=date(2026, 4, 1),
        lines=(
            _line("1200", EntrySide.DEBIT, "20.00"),
            _line("100", EntrySide.CREDIT, "20.00"),
        ),
    )
    journal = Journal()
    journal.add(later_booking)
    journal.add(earlier_booking)

    report = _report(journal)
    counter_accounts_by_booking_id = {
        line.booking_id: line.counter_account_numbers
        for line in report.lines
    }

    assert counter_accounts_by_booking_id == {
        earlier_booking.booking_id: ("100",),
        later_booking.booking_id: ("10",),
    }
    assert report.lines[0].booking_id == earlier_booking.booking_id
    assert report.ending_balance == Decimal("50.00")


def test_reversal_uses_its_own_booking_id_and_actual_positions() -> None:
    original = Booking(
        booking_id=uuid4(),
        booking_date=date(2026, 5, 1),
        lines=(
            _line("1200", EntrySide.DEBIT, "50.00"),
            _line("8400", EntrySide.CREDIT, "50.00"),
        ),
    )
    reversal = Booking(
        booking_id=uuid4(),
        booking_date=date(2026, 5, 2),
        booking_type=BookingType.REVERSAL,
        reversal_of_booking_id=original.booking_id,
        lines=(
            _line("8400", EntrySide.DEBIT, "50.00"),
            _line("1200", EntrySide.CREDIT, "50.00"),
        ),
    )
    journal = Journal()
    journal.add(original)
    journal.add(reversal)

    report = _report(journal)
    lines_by_booking_id = {line.booking_id: line for line in report.lines}

    assert set(lines_by_booking_id) == {
        original.booking_id,
        reversal.booking_id,
    }
    assert lines_by_booking_id[original.booking_id].counter_account_numbers == (
        "8400",
    )
    reversal_line = lines_by_booking_id[reversal.booking_id]
    assert reversal_line.counter_account_numbers == ("8400",)
    assert reversal_line.debit == Decimal("0.00")
    assert reversal_line.credit == Decimal("50.00")
    assert reversal_line.running_balance == Decimal("0.00")
    assert report.ending_balance == Decimal("0.00")


def test_activity_line_is_empty_when_no_distinct_opposite_account_exists() -> None:
    booking = Booking(
        booking_date=date(2026, 6, 1),
        lines=(
            _line("1200", EntrySide.DEBIT, "40.00"),
            _line("1200", EntrySide.CREDIT, "40.00"),
        ),
    )
    journal = Journal()
    journal.add(booking)

    report = _report(journal)

    assert len(report.lines) == 2
    assert all(line.counter_account_numbers == () for line in report.lines)
    assert sum((line.debit for line in report.lines), Decimal("0.00")) == Decimal(
        "40.00"
    )
    assert sum((line.credit for line in report.lines), Decimal("0.00")) == Decimal(
        "40.00"
    )
    assert report.ending_balance == Decimal("0.00")
