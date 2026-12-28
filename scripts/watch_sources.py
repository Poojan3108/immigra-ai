"""Runs the daily update watcher once, then checks every watcher's health.
Run: python -m scripts.watch_sources"""
import sys

from app import alerts, watch
from app.logging_config import configure_logging


def main() -> int:
    configure_logging()
    summary = watch.run()
    if summary.baseline:
        print(f"baseline set from {summary.documents} documents: later runs report changes from here")
    elif summary.ok:
        print(f"{summary.documents} documents, {summary.changes_found} changes found, {summary.changes_saved} new")
    else:
        print(f"failed: {summary.error_type}")
    if summary.ok:
        print(f"{alerts.explain_pending()} changes explained")
    found = watch.health()
    for problem in found:
        print(f"problem: {problem}")
    return 0 if summary.ok and not found else 1


if __name__ == "__main__":
    sys.exit(main())
