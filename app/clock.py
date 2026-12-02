from __future__ import annotations

import contextvars
from datetime import datetime

from .timeutil import as_utc, utcnow

_override: contextvars.ContextVar[datetime | None] = contextvars.ContextVar(
    "clock_override", default=None
)


def now() -> datetime:
    """Current time in UTC. Tests and the job CLI can pin it."""
    value = _override.get()
    if value is not None:
        return as_utc(value)
    return utcnow()


def set_now(value: datetime):
    return _override.set(as_utc(value))


def reset_now(token) -> None:
    _override.reset(token)
