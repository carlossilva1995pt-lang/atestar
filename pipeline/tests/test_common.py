from datetime import date

import pytest

from common import clean, day_bounds, parse_dgeg_time, parse_price


@pytest.mark.parametrize("value, expected", [
    ("1,589 €", 1.589), ("1,699 €/litro", 1.699), ("1.589", 1.589), ("2", 2.0),
    (1.589, 1.589), (2, 2.0),
    ("", None), (None, None), ("abc", None), ("€", None), ("-1,5 €", None),
    ("1.234,50 €", None), ("0,000 €", None), ("10,000 €", None), (0, None),
    (99, None), (float("nan"), None), (True, None),
])
def test_parse_price(value, expected):
    assert parse_price(value) == expected


@pytest.mark.parametrize("text, expected", [
    ("2026-12-14 15:40", "2026-12-14T15:40:00Z"),  # winter: UTC+0
    ("2026-07-14 15:40", "2026-07-14T14:40:00Z"),  # summer: UTC+1
    ("2026-07-14 00:30", "2026-07-13T23:30:00Z"),  # crosses midnight
    ("", None), (None, None), ("14/12/2026", None), ("2026-13-01 10:00", None),
])
def test_parse_dgeg_time(text, expected):
    assert parse_dgeg_time(text) == expected


@pytest.mark.parametrize("day, hours", [
    (date(2026, 12, 15), 24), (date(2026, 7, 1), 24),
    (date(2026, 3, 29), 23), (date(2026, 10, 25), 25),
])
def test_day_length(day, hours):
    start, end = day_bounds(day)
    assert (end - start).total_seconds() == hours * 3600


def test_clean():
    assert clean(" PETROPRIX  X ") == "PETROPRIX X"
    assert clean("  ") is None
