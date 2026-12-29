from datetime import date

import pytest
from newsroom_core.calendar import (
    is_market_holiday,
    is_trading_day,
    market_holiday_name,
    market_holidays,
    previous_trading_day,
)

NYSE = {
    2026: ["2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25", "2026-06-19",
           "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25"],
    2027: ["2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18",
           "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24"],
    2028: ["2028-01-17", "2028-02-21", "2028-04-14", "2028-05-29", "2028-06-19", "2028-07-04",
           "2028-09-04", "2028-11-23", "2028-12-25"],
}


@pytest.mark.parametrize("year", sorted(NYSE))
def test_matches_official_schedule(year):
    assert sorted(d.isoformat() for d in market_holidays(year)) == NYSE[year]


def test_names():
    assert market_holiday_name(date(2026, 12, 25)) == "Christmas"
    assert market_holiday_name(date(2026, 7, 3)) == "Independence Day"
    assert market_holiday_name(date(2027, 3, 26)) == "Good Friday"
    assert market_holiday_name(date(2026, 12, 24)) is None


def test_new_year_on_saturday_is_not_observed_on_friday():
    assert not is_market_holiday(date(2027, 12, 31))
    assert not is_market_holiday(date(2028, 1, 1))
    assert is_market_holiday(date(2027, 1, 1))


def test_sunday_holiday_moves_to_monday():
    assert market_holiday_name(date(2027, 7, 5)) == "Independence Day"
    assert not is_market_holiday(date(2027, 7, 4))


def test_previous_trading_day_skips_weekends_and_holidays():
    assert previous_trading_day(date(2026, 12, 28)) == date(2026, 12, 24)
    assert previous_trading_day(date(2026, 12, 25)) == date(2026, 12, 24)
    assert previous_trading_day(date(2026, 11, 30)) == date(2026, 11, 27)
    assert not is_trading_day(date(2026, 12, 26))
