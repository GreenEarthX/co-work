"""The tenor a contract listing shows (27 Nov 2026, found filming the India demo: a ten-year window read 9y)."""
from datetime import date

from app.trading_book.record import tenor_years


def test_an_inclusive_ten_year_window_is_ten_years():
    days = (date(2038, 12, 31) - date(2029, 1, 1)).days + 1
    assert tenor_years(days) == 10.0


def test_part_years_keep_one_decimal_and_no_window_is_unknown():
    assert tenor_years(183) == 0.5
    assert tenor_years(None) is None and tenor_years(0) is None
