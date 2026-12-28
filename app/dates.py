"""Date calculations for deadlines (T1.1). Plain code only: the language model never calculates a date."""
import calendar
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# Used when the browser hasn't said where the person is. A day's error at most, near midnight.
DEFAULT_TIME_ZONE = "America/New_York"


def parse_date(value: str | None) -> date | None:
    """An ISO date, or None for anything else, such as "D/S" on an I-94."""
    if not value or len(value) != 10:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def time_zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name) if name else ZoneInfo(DEFAULT_TIME_ZONE)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_TIME_ZONE)


def today_in(zone: ZoneInfo, now: datetime | None = None) -> date:
    """Today's date where the person is, not where the server is."""
    return (now or datetime.now(UTC)).astimezone(zone).date()


def add_days(start: date, days: int) -> date:
    return start + timedelta(days=days)


def add_months(start: date, months: int) -> date:
    """The same day of the month, or the month's last day when it's shorter (Aug 31 + 6 months = Feb 28 or 29)."""
    month_index = start.month - 1 + months
    year, month = start.year + month_index // 12, month_index % 12 + 1
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


def days_until(target: date, today: date) -> int:
    """Negative once the date has passed. 0 means the date is today."""
    return (target - today).days


def april_first_of_fiscal_year(fiscal_year: int) -> date:
    """The federal fiscal year runs October 1 to September 30, so FY 2027's April 1 is April 1, 2027."""
    return date(fiscal_year, 4, 1)


def days_in_periods(periods: list[tuple[date, date]]) -> int:
    """Total days covered by inclusive date ranges, counting overlapping days once."""
    covered: set[date] = set()
    for start, end in periods:
        if end < start:
            raise ValueError("A period can't end before it starts")
        covered.update(start + timedelta(days=offset) for offset in range((end - start).days + 1))
    return len(covered)


def readable(value: date) -> str:
    """For example, March 4, 2027."""
    return f"{value.strftime('%B')} {value.day}, {value.year}"
