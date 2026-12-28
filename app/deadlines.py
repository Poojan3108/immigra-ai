"""Deadlines and document mismatches from the confirmed profile (Feature 2). No language model is involved.

Rules live in data/deadline_rules.json, so a change in the law is a data update. Anything that can't be
calculated is listed with the reason, never estimated (T1.12).
"""
import json
import re
from dataclasses import dataclass, field
from datetime import date
from functools import cache
from pathlib import Path

from app import dates
from app.document_fields import field_label

RULES_FILE = Path(__file__).parent.parent / "data" / "deadline_rules.json"
SOON_DAYS = 30
UPCOMING_DAYS = 90

# Dates printed on a document that end something. Any status gets these, with no rules needed.
PRINTED_ENDS = {
    "valid_until": "End date",
    "i20_program_end": "Program end date on your I-20",
    "i20_opt_end": "OPT end date on your I-20",
    "ds2019_program_end": "Program end date on your DS-2019",
    "ead_expiry": "Your EAD expires",
    "i797_valid_until": "Your I-797 approval ends",
    "i94_admit_until": "Your I-94 admit-until date, when your permitted stay ends",
    "passport_expiry": "Your passport expires",
    "visa_expiry": "Your visa expires",
    "green_card_expiry": "Your green card expires",
}
PRINTED_NOTES = {
    "visa_expiry": "A visa is for entering the US. Its expiry date doesn't set how long you can stay; your I-94 does.",
}
DURATION_OF_STATUS = {"D/S", "DS", "D-S", "DURATION OF STATUS"}
STATUS_FIELDS = ("status_or_class", "i94_class", "i797_class", "visa_class")
_STATUS = re.compile(r"\b([A-Z]{1,2})-?(\d{1,2}[A-Z]?)\b")
_OPT_EAD_CATEGORIES = {"C3B", "C3C"}


@dataclass(frozen=True)
class Source:
    citation: str
    url: str | None = None
    rule: str | None = None
    effective_on: str | None = None


@dataclass
class Deadline:
    label: str
    due: date
    days_left: int
    level: str
    based_on: str
    source: Source
    note: str | None = None


@dataclass
class Unavailable:
    label: str
    reason: str
    source: Source | None = None


@dataclass
class Mismatch:
    first: str
    first_value: str
    second: str
    second_value: str
    why: str


@dataclass
class Count:
    """A running count, such as OPT unemployment days, with its inputs shown so the person can check it."""
    label: str
    used: int
    limit: int
    remaining: int
    inputs: list[str]
    source: Source
    note: str | None = None


@dataclass
class Tracker:
    statuses: list[str] = field(default_factory=list)
    deadlines: list[Deadline] = field(default_factory=list)
    counts: list[Count] = field(default_factory=list)
    unavailable: list[Unavailable] = field(default_factory=list)
    mismatches: list[Mismatch] = field(default_factory=list)
    statuses_without_rules: list[str] = field(default_factory=list)


@cache
def rules() -> list[dict]:
    return json.loads(RULES_FILE.read_text(encoding="utf-8"))["rules"]


def statuses_with_rules() -> set[str]:
    """Statuses with rule-based deadlines so far. Others still get their printed dates (T1.14, T1.15)."""
    return {status for rule in rules() for status in rule["statuses"]}


def _source(raw: dict) -> Source:
    return Source(raw["citation"], raw.get("url"), raw.get("rule"), raw.get("effective_on"))


def statuses_in(rows: list[tuple[str, str, str | None]]) -> list[str]:
    """Status names like F-1 or H-1B from every document's status fields, in a standard spelling."""
    found = []
    for key, value, _ in rows:
        if key not in STATUS_FIELDS:
            continue
        # Statuses such as TPS or asylee have no letter-number code, so they keep their printed name.
        codes = [f"{letters}-{number}" for letters, number in _STATUS.findall(value.upper())] or [value.strip()[:40]]
        found.extend(status for status in codes if status and status not in found)
    return found


def _opt_ead(values: dict[str, str]) -> bool:
    return re.sub(r"[^A-Z0-9]", "", values.get("ead_category", "").upper()) in _OPT_EAD_CATEGORIES


def on_stem_opt(values: dict[str, str]) -> bool:
    category = re.sub(r"[^A-Z0-9]", "", values.get("ead_category", "").upper())
    return category == "C3C" or "stem" in values.get("i20_opt_type", "").lower()


def on_opt(values: dict[str, str]) -> bool:
    """Post-completion or STEM OPT, shown by an OPT EAD or OPT dates on the I-20."""
    opt_type = values.get("i20_opt_type", "").lower()
    if "pre" in opt_type:
        return _opt_ead(values)
    return _opt_ead(values) or bool(opt_type) or "i20_opt_end" in values


def _level(days_left: int) -> str:
    if days_left < 0:
        return "passed"
    if days_left <= SOON_DAYS:
        return "soon"
    if days_left <= UPCOMING_DAYS:
        return "upcoming"
    return "later"


def _deadline(label: str, due: date, today: date, based_on: str, source: Source, note: str | None = None) -> Deadline:
    days_left = dates.days_until(due, today)
    return Deadline(label, due, days_left, _level(days_left), based_on, source, note)


def _printed(values: dict[str, str], sources: dict[str, str], today: date, tracker: Tracker) -> None:
    for key, label in PRINTED_ENDS.items():
        value = values.get(key)
        if value is None:
            continue
        document = sources.get(key) or "your document"
        if key == "i94_admit_until" and value.strip().upper() in DURATION_OF_STATUS:
            tracker.unavailable.append(Unavailable(
                "Your I-94 end date",
                "Your I-94 says D/S (duration of status), so it has no end date to count down to. Since September 15, "
                "2026, new F, J and I admissions get a fixed end date instead. The regulation text we have doesn't "
                "say how that change affects an earlier D/S admission, so ask your DSO or responsible officer.",
                Source(
                    "91 FR 44976",
                    "https://www.federalregister.gov/documents/2026/07/17/2026-14439/establishing-a-fixed-time-period-"
                    "of-admission-and-an-extension-of-stay-procedure-for-nonimmigrant",
                    effective_on="2026-09-15",
                ),
            ))
            continue
        due = dates.parse_date(value)
        if due is None:
            tracker.unavailable.append(Unavailable(label, f"Your {document} shows \"{value}\", which isn't a date we can count to."))
            continue
        tracker.deadlines.append(_deadline(
            label, due, today, f"Printed on your {document}", Source(f"Your {document}"), PRINTED_NOTES.get(key)
        ))


def _applies(rule: dict, statuses: list[str], opt: bool) -> bool:
    if not set(rule["statuses"]) & set(statuses):
        return False
    when = rule.get("when")
    return when is None or (when == "on_opt") == opt


def _base(rule: dict, values: dict[str, str]) -> tuple[str, date] | None:
    for key in rule["base"]:
        if key.startswith("ead_") and not _opt_ead(values):
            continue
        parsed = dates.parse_date(values.get(key))
        if parsed:
            return key, parsed
    return None


def _opt_period(values: dict[str, str]) -> tuple[str, date | None, date | None]:
    """Where OPT counting starts and ends, and the field the start came from."""
    end = dates.parse_date(values.get("ead_expiry")) if _opt_ead(values) else None
    end = end or dates.parse_date(values.get("i20_opt_end"))
    entered = dates.parse_date(values.get("entered_opt_first_start"))
    if entered:
        return "entered_opt_first_start", entered, end
    if on_stem_opt(values):
        # The 150-day limit counts from the first OPT period, which a STEM EAD doesn't show.
        return "", None, end
    for key in ("ead_valid_from", "i20_opt_start"):
        if key.startswith("ead_") and not _opt_ead(values):
            continue
        start = dates.parse_date(values.get(key))
        if start:
            return key, start, end
    return "", None, end


def _unemployment(
    rule: dict, values: dict[str, str], jobs: list[tuple[date, date | None]], today: date, tracker: Tracker
) -> None:
    source = _source(rule["source"])
    start_key, start, end = _opt_period(values)
    if start is None:
        needed = "the first day of your post-completion OPT" if on_stem_opt(values) else "your OPT start date"
        tracker.unavailable.append(Unavailable(
            rule["label"], f"{rule['reason']} We also need {needed}, which you can add on the same page.", source
        ))
        return
    if not jobs and values.get("entered_no_jobs") != "yes":
        tracker.unavailable.append(Unavailable(rule["label"], rule["reason"], source))
        return
    limit = rule["stem_limit_days"] if on_stem_opt(values) else rule["limit_days"]
    last = min(today, end) if end else today
    used = 0
    if last >= start:
        worked = [(max(job_start, start), min(job_end or last, last)) for job_start, job_end in jobs]
        used = (last - start).days + 1 - dates.days_in_periods([(a, b) for a, b in worked if a <= b])
    remaining = limit - used
    inputs = [
        f"Counting from {field_label(start_key, with_document=True)}, {dates.readable(start)}",
        f"Up to {dates.readable(last)}" + (" (today)" if last == today else " (the end of your OPT)"),
    ]
    inputs += [
        f"Job from {dates.readable(job_start)} to {dates.readable(job_end) if job_end else 'now'}"
        for job_start, job_end in jobs
    ] or ["No jobs entered"]
    tracker.counts.append(Count(rule["label"], used, limit, remaining, inputs, source, rule.get("note")))
    working_today = any(job_start <= today and (job_end is None or job_end >= today) for job_start, job_end in jobs)
    if start <= today and not working_today and remaining > 0:
        reached = dates.add_days(today, remaining)
        if end is None or reached <= end:
            tracker.deadlines.append(_deadline(
                "You'd reach the OPT unemployment limit on this day if you don't start work", reached, today,
                f"{used} of {limit} days used as of {dates.readable(today)}, so {remaining} left",
                source, rule.get("note"),
            ))


def _cap_gap(rule: dict, values: dict[str, str], today: date, tracker: Tracker) -> None:
    source = _source(rule["source"])
    year = values.get("entered_cap_fiscal_year", "")
    status = values.get("entered_cap_status", "")
    if not year.isdigit():
        tracker.unavailable.append(Unavailable(rule["label"], rule["reason"], source))
        return
    if status == "ended":
        tracker.unavailable.append(Unavailable(rule["label"], rule["ended"], source))
        return
    april = dates.april_first_of_fiscal_year(int(year))
    if status == "approved":
        start = dates.parse_date(values.get("i797_valid_from"))
        if start is None:
            tracker.unavailable.append(Unavailable(
                rule["label"],
                "For an approved petition this depends on its start date. Upload your I-797 approval notice, "
                "or add its valid-from date to your profile.",
                source,
            ))
            return
        due = min(april, start)
        based_on = f"The earlier of April 1 of fiscal year {year} and your I-797 valid-from date, {dates.readable(start)}"
    else:
        due = april
        based_on = (
            f"April 1 of fiscal year {year}, because the petition hasn't been approved. "
            "If it's approved with an earlier start date, it ends on that date instead"
        )
    tracker.deadlines.append(_deadline(rule["label"], due, today, based_on, source, rule.get("note")))


def _job_loss(rule: dict, values: dict[str, str], today: date, tracker: Tracker) -> None:
    source = _source(rule["source"])
    last_day = dates.parse_date(values.get("entered_last_work_day"))
    if last_day is None:
        tracker.unavailable.append(Unavailable(rule["label"], rule["reason"], source))
        return
    ends = [(key, dates.parse_date(values.get(key))) for key in ("i94_admit_until", "i797_valid_until")]
    ends = [(key, value) for key, value in ends if value]
    if not ends:
        tracker.unavailable.append(Unavailable(
            rule["label"], "This also depends on when your approved stay ends. Add your I-94 or I-797 to your profile.", source
        ))
        return
    end_key, end = min(ends, key=lambda pair: pair[1])
    due = min(dates.add_days(last_day, rule["days"]), end)
    based_on = (
        f"The earlier of your last day of work, {dates.readable(last_day)}, plus {rule['days']} days, "
        f"and your {field_label(end_key, with_document=True)}, {dates.readable(end)}"
    )
    tracker.deadlines.append(_deadline(rule["label"], due, today, based_on, source, rule.get("note")))


def _apply_rules(
    values: dict[str, str], statuses: list[str], jobs: list[tuple[date, date | None]], today: date, tracker: Tracker
) -> None:
    opt = on_opt(values)
    for rule in rules():
        # A petition the person entered counts even off OPT, because the regulation covers any F-1 student.
        entered_cap = rule["kind"] == "cap_gap" and "entered_cap_fiscal_year" in values and "F-1" in statuses
        if not (_applies(rule, statuses, opt) or entered_cap):
            continue
        source = _source(rule["source"])
        if rule["kind"] == "unemployment":
            _unemployment(rule, values, jobs, today, tracker)
        elif rule["kind"] == "cap_gap":
            _cap_gap(rule, values, today, tracker)
        elif rule["kind"] == "job_loss":
            _job_loss(rule, values, today, tracker)
        elif rule["kind"] == "needs_input":
            tracker.unavailable.append(Unavailable(rule["label"], rule["reason"], source))
        elif rule["kind"] == "not_calculated":
            if all(key in values for key in rule["requires"]):
                tracker.unavailable.append(Unavailable(rule["label"], rule["reason"], source))
        elif rule["kind"] == "offset":
            found = _base(rule, values)
            if found is None:
                needed = " or ".join(field_label(key, with_document=True) for key in rule["base"])
                tracker.unavailable.append(Unavailable(
                    rule["label"], f"We need your {needed} to calculate this. You can add it from your profile.", source
                ))
                continue
            key, start = found
            if "months" in rule:
                due, step = dates.add_months(start, rule["months"]), f"{rule['months']} months"
            else:
                due, step = dates.add_days(start, rule["days"]), f"{rule['days']} days"
            based_on = f"{field_label(key, with_document=True)}, {dates.readable(start)}, plus {step}"
            tracker.deadlines.append(_deadline(rule["label"], due, today, based_on, source, rule.get("note")))


def _compare(values: dict[str, str], first: str, second: str) -> tuple[date, date] | None:
    a, b = dates.parse_date(values.get(first)), dates.parse_date(values.get(second))
    return (a, b) if a and b else None


def _mismatches(values: dict[str, str], rows: list[tuple[str, str, str | None]]) -> list[Mismatch]:
    found = []

    def add(first: str, second: str, why: str) -> None:
        found.append(Mismatch(
            field_label(first, with_document=True), dates.readable(dates.parse_date(values[first])),
            field_label(second, with_document=True), dates.readable(dates.parse_date(values[second])), why,
        ))

    pair = _compare(values, "i94_admit_until", "i797_valid_until")
    if pair and pair[0] < pair[1]:
        add("i94_admit_until", "i797_valid_until",
            "Your permitted stay follows your I-94, so it may end before your approval does. This often happens when "
            "a passport expires early. Talk to your employer's immigration attorney before the I-94 date.")
    pair = _compare(values, "i94_admit_until", "i20_program_end")
    if pair and pair[0] < pair[1]:
        add("i94_admit_until", "i20_program_end",
            "Your I-94 ends before your program does, so you may need to apply for an extension of stay before the "
            "I-94 date. Ask your DSO.")
    if _opt_ead(values):
        for ead_key, i20_key in (("ead_valid_from", "i20_opt_start"), ("ead_expiry", "i20_opt_end")):
            pair = _compare(values, ead_key, i20_key)
            if pair and pair[0] != pair[1]:
                add(ead_key, i20_key,
                    "Your EAD is what allows you to work, and its dates can differ from the ones your school "
                    "recommended. Work only within the EAD dates, and ask your DSO to update your record if needed.")
    for later in ("i94_admit_until", "i797_valid_until", "i20_program_end"):
        pair = _compare(values, "passport_expiry", later)
        if pair and pair[0] < pair[1]:
            add("passport_expiry", later,
                "Your passport expires first. You'll need a valid passport to travel, and an expiring passport can "
                "shorten the stay you're given when you enter. Renew it through your country's embassy or consulate.")

    # The same detail with different values on two documents, such as a status that has changed.
    by_key: dict[str, list[tuple[str, str]]] = {}
    for key, value, source in rows:
        by_key.setdefault(key, []).append((value, source or "a document"))
    for key, seen in by_key.items():
        if key == "document_type" or len({value for value, _ in seen}) < 2:
            continue
        (value_a, source_a), (value_b, source_b) = seen[0], seen[1]
        name = field_label(key).lower()
        found.append(Mismatch(
            f"{source_a} {name}", value_a, f"{source_b} {name}", value_b,
            "Your documents disagree on this. One may be older than the other. Check which one is current, "
            "and ask your DSO or attorney if you're not sure.",
        ))
    return found


def track(
    rows: list[tuple[str, str, str | None]], today: date, jobs: list[tuple[date, date | None]] = ()
) -> Tracker:
    """rows are the confirmed profile, as profile.saved_rows returns it. jobs are (start, end or None)."""
    values: dict[str, str] = {}
    sources: dict[str, str] = {}
    for key, value, source in rows:
        values.setdefault(key, value)
        sources.setdefault(key, source or "")
    tracker = Tracker(statuses=statuses_in(rows))
    _printed(values, sources, today, tracker)
    _apply_rules(values, tracker.statuses, list(jobs), today, tracker)
    tracker.mismatches = _mismatches(values, rows)
    tracker.statuses_without_rules = [status for status in tracker.statuses if status not in statuses_with_rules()]
    tracker.deadlines.sort(key=lambda deadline: deadline.due)
    return tracker


def as_profile_rows(tracker: Tracker) -> list[tuple[str, str, str | None]]:
    """The tracker's dates in profile form, so Q&A repeats these instead of working out its own (T1.13)."""
    rows = [
        (f"tracker: {deadline.label}", deadline.due.isoformat(), "Deadline tracker")
        for deadline in tracker.deadlines
        if deadline.source.citation.startswith(("8 CFR", "22 CFR"))
    ]
    for count in tracker.counts:
        rows.append((f"tracker: {count.label} used", str(count.used), "Deadline tracker"))
        rows.append((f"tracker: {count.label} left", str(count.remaining), "Deadline tracker"))
    return rows
