"""Watches official sources for changes (Feature 6: A1.1, A1.5, A1.12).

Only the Federal Register accepts our requests. USCIS, State Department and Visa Bulletin pages refuse
scripts and aren't bypassed (D19), so their watchers wait on a permitted channel (A1.2 to A1.4).

Each daily run refreshes the rule tracker and compares it with the tracker before the refresh. A rule
gives at most one change per run: its stage change if it has one (including taking effect on its date),
otherwise its new documents. Every change waits for a person's review before any alert goes out (D27).
A run that fails, or finds far fewer documents than the last, raises an alarm instead of going silent.
"""
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import httpx

from app import email_sender, federal_register, rule_tracker
from app.config import settings
from app.db import admin_connection

logger = logging.getLogger(__name__)

FEDERAL_REGISTER = "federal_register"
# A run with fewer documents than this share of the last good run is treated as broken, and the
# tracker isn't replaced, so a bad response can't wipe it.
MIN_DOCUMENT_SHARE = 0.5
STALE_AFTER = timedelta(hours=36)
ALARM_SUBJECT = "Visa Assistant: an update watcher needs attention"
# Notices that change nothing for anyone, so they never become alerts.
_IGNORED_KINDS = (rule_tracker.CORRECTION, rule_tracker.OTHER)


@dataclass
class Change:
    rule_id: str
    rule_title: str
    kind: str
    citation: str
    document_title: str
    url: str
    from_stage: str | None
    to_stage: str
    note: str
    published_on: date | None
    # The official text the explanation is written from (A1.8): a reviewed entry's own words here, and a
    # Federal Register document's abstract, filled in by run.
    source_text: str = ""


@dataclass
class RunSummary:
    ok: bool
    documents: int = 0
    changes_found: int = 0
    changes_saved: int = 0
    baseline: bool = False
    error_type: str | None = None


class TooFewDocuments(Exception):
    """The source answered, but with far fewer documents than before, which usually means it's broken."""


def _previous(before: list[rule_tracker.TrackedRule], rule: rule_tracker.TrackedRule) -> rule_tracker.TrackedRule | None:
    """The same rule before the refresh. Its id can change when a new document links two RINs, so a shared
    RIN or document also counts."""
    names = {rule.id, *rule.rins, *(d.citation for d in rule.documents)}
    return next(
        (old for old in before if names & {old.id, *old.rins, *(d.citation for d in old.documents)}),
        None,
    )


def find_changes(
    before: list[rule_tracker.TrackedRule], after: list[rule_tracker.TrackedRule], last_run: date, today: date,
) -> list[Change]:
    changes = []
    for rule in after:
        old = _previous(before, rule)
        known = {(d.kind, d.citation) for d in old.documents} if old else set()
        new = [d for d in rule.documents if (d.kind, d.citation) not in known and d.kind not in _IGNORED_KINDS]
        stage = rule.stage(today)
        old_stage = rule_tracker.stage_of(old.documents, last_run) if old else None
        if old_stage is not None and old_stage.name != stage.name:
            # The document that moved the stage: a new one if there is one, otherwise the one the stage rests on,
            # such as a final rule whose effective date has arrived.
            document = new[-1] if new else (stage.basis or rule.documents[-1])
            changes.append(_change(rule, "stage_change", document, old_stage.name, stage))
        elif new:
            changes.append(_change(rule, "new_document", new[-1], old_stage.name if old_stage else None, stage))
    return changes


def _change(rule, kind, document: rule_tracker.RuleDocument, from_stage, stage: rule_tracker.Stage) -> Change:
    reviewed = document.checked_by and document.checked_on
    source = " ".join(part for part in (document.title, document.court, document.scope) if part) if reviewed else ""
    return Change(
        rule.id, rule.title, kind, document.citation, document.title, document.url, from_stage, stage.name,
        rule_tracker.describe(stage), document.published_on, source,
    )


_LAST_GOOD_RUN = """
select started_at, documents from public.watcher_runs
where watcher = %s and ok order by started_at desc limit 1
"""
_START = "insert into public.watcher_runs (watcher) values (%s) returning id"
_FINISH = """
update public.watcher_runs set finished_at = now(), ok = %s, error_type = %s, documents = %s, changes = %s
where id = %s
"""
_INSERT_CHANGE = """
insert into public.rule_changes (rule_id, rule_title, kind, citation, document_title, url, from_stage, to_stage,
    note, published_on, detected_on, source_text)
values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
on conflict (rule_id, kind, citation, to_stage) do nothing
"""


def run(today: date | None = None, fetch=None) -> RunSummary:
    """One Federal Register watch run. fetch replaces the API call in tests."""
    today = today or datetime.now(UTC).date()
    with admin_connection() as connection:
        run_id = connection.execute(_START, (FEDERAL_REGISTER,)).fetchone()[0]
    summary = RunSummary(ok=False)
    try:
        with admin_connection() as connection:
            last = connection.execute(_LAST_GOOD_RUN, (FEDERAL_REGISTER,)).fetchone()
            before = rule_tracker.read(connection)
        documents = fetch(today) if fetch else _fetch(today)
        summary.documents = len(documents)
        if not documents or (last and last[1] and len(documents) < last[1] * MIN_DOCUMENT_SHARE):
            raise TooFewDocuments
        with admin_connection() as connection:
            after = rule_tracker.save(documents, connection)
            # The first run, or one after the tracker was emptied, only sets the baseline: every rule would
            # otherwise look new.
            if last is None or not before:
                summary.baseline = True
            else:
                changes = find_changes(before, after, last[0].date(), today)
                summary.changes_found = len(changes)
                abstracts = {d.get("citation"): d.get("abstract") or "" for d in documents}
                for change in changes:
                    change.source_text = change.source_text or abstracts.get(change.citation, "")
                    inserted = connection.execute(_INSERT_CHANGE, (
                        change.rule_id, change.rule_title, change.kind, change.citation, change.document_title,
                        change.url, change.from_stage, change.to_stage, change.note, change.published_on, today,
                        change.source_text,
                    )).rowcount
                    summary.changes_saved += inserted
        summary.ok = True
    except Exception as error:
        summary.error_type = type(error).__name__
        logger.error("watcher_failed: %s %s", FEDERAL_REGISTER, summary.error_type)
    with admin_connection() as connection:
        connection.execute(_FINISH, (summary.ok, summary.error_type, summary.documents, summary.changes_saved, run_id))
    if not summary.ok:
        alarm([f"{FEDERAL_REGISTER} run failed: {summary.error_type}"])
    logger.info("watcher_finished: %s ok=%s changes=%s", FEDERAL_REGISTER, summary.ok, summary.changes_saved)
    return summary


def _fetch(today: date) -> list[dict]:
    with httpx.Client(headers=federal_register.HEADERS, timeout=60, follow_redirects=True) as client:
        return federal_register.documents(client, today)


def problems(runs: list[tuple[datetime, bool | None, str | None]], now: datetime) -> list[str]:
    """What's wrong with a watcher, from its runs newest first as (started_at, ok, error_type)."""
    if not runs:
        return [f"{FEDERAL_REGISTER} has never run"]
    found = []
    started, ok, error_type = runs[0]
    if ok is False:
        found.append(f"{FEDERAL_REGISTER} last run failed: {error_type}")
    good = [started for started, ok, _ in runs if ok]
    if not good or now - good[0] > STALE_AFTER:
        found.append(f"{FEDERAL_REGISTER} has had no successful run in {int(STALE_AFTER.total_seconds() // 3600)} hours")
    return found


def health(now: datetime | None = None) -> list[str]:
    with admin_connection() as connection:
        runs = connection.execute(
            "select started_at, ok, error_type from public.watcher_runs where watcher = %s "
            "order by started_at desc limit 20",
            (FEDERAL_REGISTER,),
        ).fetchall()
    return problems(runs, now or datetime.now(UTC))


def alarm(found: list[str]) -> bool:
    """Tells the admin. The text names only the watcher and the error type, never anyone's data."""
    logger.error("watcher_alarm: %s", "; ".join(found))
    if not settings.admin_email:
        logger.error("watcher_alarm_no_recipient")
        return False
    text = "These update watchers need attention:\n\n" + "\n".join(f"- {item}" for item in found)
    return email_sender.send(settings.admin_email, ALARM_SUBJECT, text)
