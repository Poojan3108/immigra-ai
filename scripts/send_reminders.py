"""Sends today's deadline reminders. Run: python -m scripts.send_reminders"""
import sys

from app.logging_config import configure_logging
from app.reminders import run


def main() -> int:
    configure_logging()
    summary = run()
    print(f"{summary.people} people with reminders on: {summary.emails_sent} sent, {summary.not_sent} not sent, "
          f"{len(summary.errors)} errors")
    return 1 if summary.errors else 0


if __name__ == "__main__":
    sys.exit(main())
