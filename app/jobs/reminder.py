from __future__ import annotations

import argparse
import json
import sys

from ..db import get_session_factory
from .monthly_report import parse_now
from .scheduler import run_reminders


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check the 5th business day reminder for an unpublished previous-month report."
    )
    parser.add_argument("--now", default=None, help="Injectable current time in ISO 8601.")
    args = parser.parse_args(argv)
    now = parse_now(args.now)
    session = get_session_factory()()
    try:
        reminders = run_reminders(session, now)
        session.commit()
    finally:
        session.close()
    print(json.dumps({"now": now.isoformat(), "reminders": reminders}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
