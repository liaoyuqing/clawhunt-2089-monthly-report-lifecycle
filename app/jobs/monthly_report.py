from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime

from ..clock import now as clock_now
from ..db import get_session_factory
from .scheduler import run_due


def parse_now(raw: str | None) -> datetime:
    if raw is None:
        return clock_now()
    value = raw.strip()
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    return datetime.fromisoformat(value)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Monthly report scheduler tick: generation and overdue reminders."
    )
    parser.add_argument(
        "--now",
        default=None,
        help="Injectable current time in ISO 8601, for example 2026-12-02T09:00:00+08:00.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Run generation even outside the 09:00 window, e.g. an operational replay.",
    )
    args = parser.parse_args(argv)
    now = parse_now(args.now)
    session = get_session_factory()()
    try:
        result = run_due(session, now, force=args.force)
    finally:
        session.close()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
