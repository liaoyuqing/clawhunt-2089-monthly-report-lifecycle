from __future__ import annotations

from datetime import date

# Public holidays are tenant data in production. The stub keeps an injectable
# set so a scheduler test can pin a specific business calendar.
HOLIDAYS: frozenset[date] = frozenset()


def is_business_day(value: date) -> bool:
    return value.weekday() < 5 and value not in HOLIDAYS
