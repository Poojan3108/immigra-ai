from datetime import UTC, date, datetime

import pytest

from app import dates


def test_parse_date_rejects_duration_of_status_and_bad_dates():
    assert dates.parse_date("2027-03-04") == date(2027, 3, 4)
    for value in ("D/S", "", None, "2027-02-30", "03/04/2027"):
        assert dates.parse_date(value) is None


def test_add_months_keeps_the_day_or_uses_the_last_day_of_a_short_month():
    assert dates.add_months(date(2026, 1, 15), 6) == date(2026, 7, 15)
    assert dates.add_months(date(2026, 8, 31), 6) == date(2027, 2, 28)
    assert dates.add_months(date(2027, 8, 31), 6) == date(2028, 2, 29)  # leap year
    assert dates.add_months(date(2026, 12, 31), 2) == date(2027, 2, 28)
    assert dates.add_months(date(2026, 10, 1), 3) == date(2027, 1, 1)  # across a year end


def test_add_days_across_leap_day_and_year_end():
    assert dates.add_days(date(2028, 2, 28), 1) == date(2028, 2, 29)
    assert dates.add_days(date(2027, 2, 28), 1) == date(2027, 3, 1)
    assert dates.add_days(date(2026, 12, 15), 30) == date(2027, 1, 14)


def test_days_until_counts_today_as_zero_and_past_as_negative():
    today = date(2026, 11, 3)
    assert dates.days_until(date(2026, 11, 3), today) == 0
    assert dates.days_until(date(2026, 11, 4), today) == 1
    assert dates.days_until(date(2026, 11, 1), today) == -2


def test_today_is_the_persons_date_not_the_servers():
    # 03:00 UTC on Nov 4 is still Nov 3 in California and already Nov 4 in India.
    now = datetime(2026, 11, 4, 3, 0, tzinfo=UTC)
    assert dates.today_in(dates.time_zone("America/Los_Angeles"), now) == date(2026, 11, 3)
    assert dates.today_in(dates.time_zone("Asia/Kolkata"), now) == date(2026, 11, 4)


def test_unknown_time_zone_falls_back_to_the_default():
    assert dates.time_zone("Not/AZone").key == dates.DEFAULT_TIME_ZONE
    assert dates.time_zone("../../etc/passwd").key == dates.DEFAULT_TIME_ZONE
    assert dates.time_zone(None).key == dates.DEFAULT_TIME_ZONE


def test_april_first_of_fiscal_year():
    assert dates.april_first_of_fiscal_year(2027) == date(2027, 4, 1)


def test_days_in_periods_counts_inclusive_days_once():
    assert dates.days_in_periods([(date(2026, 1, 1), date(2026, 1, 1))]) == 1
    assert dates.days_in_periods([(date(2026, 1, 1), date(2026, 1, 10)), (date(2026, 1, 5), date(2026, 1, 12))]) == 12
    assert dates.days_in_periods([(date(2028, 2, 28), date(2028, 3, 1))]) == 3  # leap day counted
    with pytest.raises(ValueError):
        dates.days_in_periods([(date(2026, 1, 2), date(2026, 1, 1))])


def test_readable():
    assert dates.readable(date(2027, 3, 4)) == "March 4, 2027"
