"""Emails people before their tracked dates (T1.11).

Each reminder goes out once per interval. The email says only that a date is coming up, never which one,
what status it's about or any value from the profile, because email isn't private.
"""
import hashlib
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime

from app import dates, deadlines, email_sender, profile
from app.config import settings
from app.db import admin_connection, user_transaction

logger = logging.getLogger(__name__)

# Days before a date. A missed run catches up with the nearest interval only, so nobody gets a burst.
REMINDER_DAYS = (90, 30, 7, 1)
SUBJECT = "A date you're tracking is coming up"


def due_interval(days_left: int) -> int | None:
    """The interval a date falls in today, or None if it's passed or too far off."""
    if days_left < 0:
        return None
    matching = [days for days in REMINDER_DAYS if days_left <= days]
    return min(matching) if matching else None


def deadline_hash(user_id: str, deadline: deadlines.Deadline) -> str:
    """Stands in for the deadline in the sent log. A changed date gets a new hash, so it's reminded again."""
    return hashlib.sha256(f"{user_id}|{deadline.label}|{deadline.due.isoformat()}".encode()).hexdigest()[:32]


def due_reminders(user_id: str, tracker: deadlines.Tracker) -> list[tuple[str, int, int]]:
    """(hash, interval, days left) for each date that's in a reminder interval today."""
    found = []
    for deadline in tracker.deadlines:
        interval = due_interval(deadline.days_left)
        if interval is not None:
            found.append((deadline_hash(user_id, deadline), interval, deadline.days_left))
    return found


def message(count: int, nearest_days: int) -> str:
    when = "today" if nearest_days == 0 else "tomorrow" if nearest_days == 1 else f"in {nearest_days} days"
    opening = "A date you're tracking is coming up." if count == 1 else f"{count} dates you're tracking are coming up."
    return (
        f"Hello,\n\n{opening} The nearest is {when}.\n\n"
        f"Log in to see the details: {settings.app_url.rstrip('/')}/tracker\n\n"
        "For your privacy, this email doesn't say what the dates are.\n"
        "You get these because you turned on reminders. You can turn them off on the same page.\n"
    )


@dataclass
class RunSummary:
    people: int = 0
    emails_sent: int = 0
    not_sent: int = 0
    errors: list[str] = field(default_factory=list)


def _sent(user_id: str) -> set[tuple[str, int]]:
    with user_transaction(user_id) as connection:
        return set(connection.execute("select deadline_hash, days_before from public.reminders_sent").fetchall())


def _mark_sent(user_id: str, reminders: list[tuple[str, int, int]]) -> None:
    with user_transaction(user_id) as connection:
        for deadline_hash_value, interval, _ in reminders:
            connection.execute(
                "insert into public.reminders_sent (user_id, deadline_hash, days_before) values (%s, %s, %s) "
                "on conflict do nothing",
                (user_id, deadline_hash_value, interval),
            )


def remind(user_id: str, email: str, time_zone: str, now: datetime) -> bool | None:
    """Sends one person's reminders. None when nothing was due, otherwise whether the email went out."""
    rows = profile.saved_rows(user_id)
    jobs = [(start, end) for _, start, end in profile.job_periods(user_id)]
    tracker = deadlines.track(rows, dates.today_in(dates.time_zone(time_zone), now), jobs)
    already = _sent(user_id)
    new = [item for item in due_reminders(user_id, tracker) if (item[0], item[1]) not in already]
    if not new:
        return None
    if not email_sender.send(email, SUBJECT, message(len(new), min(days for _, _, days in new))):
        return False
    _mark_sent(user_id, new)
    return True


def run(now: datetime | None = None) -> RunSummary:
    now = now or datetime.now(UTC)
    # The admin connection only lists who asked for reminders. Their data is read under row-level security.
    with admin_connection() as connection:
        people = connection.execute(
            "select s.user_id::text, u.email, s.time_zone from public.reminder_settings s "
            "join auth.users u on u.id = s.user_id where s.enabled and u.email is not null"
        ).fetchall()
    summary = RunSummary(people=len(people))
    for user_id, email, time_zone in people:
        try:
            result = remind(user_id, email, time_zone, now)
        except Exception as error:  # One person's problem mustn't stop everyone else's reminders.
            # The error type only: a traceback could carry profile values.
            logger.error("reminder_failed: %s", type(error).__name__)
            summary.errors.append(type(error).__name__)
            continue
        if result is True:
            summary.emails_sent += 1
        elif result is False:
            summary.not_sent += 1
    logger.info("reminder_run_finished: %s sent, %s not sent", summary.emails_sent, summary.not_sent)
    return summary
