from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from .services.calendar_stub import is_business_day

# The business calendar is fixed to UTC+08:00. China standard time has no
# daylight saving rule, so a fixed offset keeps the code independent from the
# IANA time zone database that is missing on some Windows hosts.
CST = timezone(timedelta(hours=8), "CST")
UTC = timezone.utc


def utcnow() -> datetime:
    return datetime.now(tz=UTC)


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def to_cst(value: datetime) -> datetime:
    return as_utc(value).astimezone(CST)


def iso_cst(value: datetime | None) -> str | None:
    if value is None:
        return None
    return to_cst(value).isoformat(timespec="seconds")


def month_start(value: datetime) -> datetime:
    local = to_cst(value)
    return local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def previous_month_period(now: datetime) -> tuple[datetime, datetime]:
    """Return (period_start, period_end) of the month before ``now``.

    ``period_end`` is the last second of that month in UTC+08:00, which is the
    data cut-off required for the monthly report.
    """
    first_of_current = month_start(now)
    period_end = first_of_current - timedelta(seconds=1)
    period_start = period_end.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return period_start, period_end


def nth_business_day(year: int, month: int, n: int) -> date:
    if n < 1:
        raise ValueError("n must be at least 1")
    cursor = date(year, month, 1)
    counted = 0
    while cursor.month == month:
        if is_business_day(cursor):
            counted += 1
            if counted == n:
                return cursor
        cursor += timedelta(days=1)
    raise ValueError(f"month {year}-{month:02d} has fewer than {n} business days")


def fifth_business_day(year: int, month: int) -> date:
    return nth_business_day(year, month, 5)
