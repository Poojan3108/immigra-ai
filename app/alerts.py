"""Explains official changes and works out whom they touch (Feature 6: A1.7, A1.8).

One model call per change, never per person. The model writes a short summary and do and don't lists from
the change's own official text, and names the statuses that text covers. Code keeps only points whose quote
appears word for word in that text, and statuses whose quote names them. The stage (proposed, in effect,
blocked) comes from the rule tracker, never from the model, so a proposal can't read as law. A person reads
the whole explanation before approving it (D27).

Matching leans toward telling someone: a change naming F-1 reaches everyone whose documents say F-1,
including people on OPT. Nothing here ever tells a person a change doesn't affect them.
"""
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta

from app import ai, answers, deadlines, email_sender, profile, rule_tracker
from app.config import settings
from app.db import admin_connection, user_transaction
from app.rumors import official_references, quote_found

logger = logging.getLogger(__name__)

EXCERPT_CHARACTERS = 4000
MAX_SUMMARY = 3
MAX_ACTIONS = 3
# Explanations per run, spaced out, to stay inside Groq's free per-minute limit. Most days have none.
EXPLAIN_PER_RUN = 2
SECONDS_BETWEEN_CALLS = 30

# Ways the official text names a status besides its code, such as "optional practical training".
# Matched as whole words at the start, so "naturaliz" covers naturalization and naturalize.
_TERMS = {
    "F-1-OPT": ("optional practical training",),
    "F-1-STEM-OPT": ("stem opt", "stem optional practical training", "24 month extension"),
    "PENDING-I-485": ("adjustment of status", "i 485"),
    "PENDING-I-140": ("i 140", "immigrant petition for alien worker"),
    "PENDING-FAMILY": ("i 130", "petition for alien relative"),
    "N-400-APPLICANT": ("naturaliz", "n 400"),
    "LPR": ("lawful permanent resident", "permanent resident"),
    "CPR": ("conditional permanent resident", "conditional resident", "conditional basis"),
    "ASYLEE": ("asylee", "granted asylum"),
    "ASYLUM-SEEKER": ("asylum applicant", "applicants for asylum", "application for asylum", "asylum seeker"),
    "VWP": ("visa waiver", "esta"),
    "OUT-OF-STATUS": ("out of status", "failure to maintain status", "failed to maintain status"),
    "OVERSTAY": ("overstay", "unlawful presence", "unlawfully present"),
    "REMOVAL-PROCEEDINGS": ("removal proceedings",),
    "UNDOCUMENTED": ("entered without inspection", "present without admission", "unlawfully present"),
    "PAROLEE": ("parolee", "paroled"),
    "REFUGEE": ("refugee",),
    "SIJ": ("special immigrant juvenile",),
    "TPS": ("temporary protected status", "tps"),
    "DACA": ("deferred action for childhood arrivals", "daca"),
    "VAWA": ("vawa", "violence against women"),
    "NATO": ("nato",),
    "TD": ("td nonimmigrant", "td status", "td classification"),
    "K-1": ("fianc",),
}
_CLASS_WORDS = re.compile(r"\b(classifications?|nonimmigrants?|categor(y|ies)|visas?)\b", re.IGNORECASE)
_LETTERS = re.compile(r"^([A-Z]{1,2})(?:-\d|$)")

PROMPT = """You explain an official US immigration change to the people it affects. Use ONLY the source text.

Change: {title} ({citation})
Stage, from our rule tracker: {stage}

Source text:
\"\"\"
{source}
\"\"\"

Status codes and names:
{statuses}

Reply with JSON:
{{"statuses": [{{"code": "F-1", "quote": "..."}}],
 "summary": [{{"text": "...", "quote": "..."}}],
 "do": [{{"text": "...", "quote": "..."}}],
 "dont": [{{"text": "...", "quote": "..."}}]}}

Rules:
- Every item needs "quote": words copied exactly from the source text that back it. If nothing backs a point, leave it out.
- "statuses": only codes from the list whose people the quote names or plainly describes, such as "the F, J, and I classifications" for F-1, F-2, J-1, J-2 and I. Never infer a status from the topic alone.
- "summary": at most {summary} short plain-English sentences on what changes and for whom.
- "do" and "dont": at most {actions} each, only steps the source itself states, such as a comment deadline or a date by which something must be filed. Leave them empty rather than add advice the source doesn't give.
- Keep the stage above: never call a proposed rule law, or a rule that isn't in effect yet in effect.
- Write numbers and dates exactly as the quote has them.
"""


@dataclass
class Point:
    text: str
    quote: str


@dataclass
class Explanation:
    statuses: list[tuple[str, str]] = field(default_factory=list)
    summary: list[Point] = field(default_factory=list)
    do: list[Point] = field(default_factory=list)
    dont: list[Point] = field(default_factory=list)
    # Fixed sentences from the tracker stage, which the model never writes. Their source is the tracker.
    stage: list[str] = field(default_factory=list)
    stage_donts: list[str] = field(default_factory=list)

    def as_json(self) -> dict:
        points = lambda items: [{"text": p.text, "quote": p.quote} for p in items]  # noqa: E731
        return {
            "statuses": [{"code": code, "quote": quote} for code, quote in self.statuses],
            "summary": points(self.summary), "do": points(self.do), "dont": points(self.dont), "stage": self.stage,
            "stage_donts": self.stage_donts,
        }


def _normalize(text: str) -> str:
    return answers._normalize(answers._HYPHENS.sub("-", text))


def names_status(code: str, quote: str) -> bool:
    """The quote names this status: by its code (F-1), by its letter beside a word like "classification"
    ("the F, J, and I classifications"), or by its name in law ("temporary protected status")."""
    normal = f" {_normalize(quote)} "
    if any(f" {term}" in normal for term in _TERMS.get(code, ())):
        return True
    if code in _TERMS:
        return False
    base = re.match(r"^[A-Z]{1,2}-\d{1,2}[A-Z]?", code)
    if base and f" {_normalize(base.group())} " in normal:
        return True
    letters = _LETTERS.match(code)
    if letters and _CLASS_WORDS.search(quote):
        letter = re.escape(letters.group(1))
        return re.search(rf"(?<![\w-]){letter}(?![\w-])", answers._HYPHENS.sub("-", quote)) is not None
    return False


def _numbers_backed(text: str, quote: str) -> bool:
    quoted = f" {_normalize(quote)} "
    return all(
        f" {_normalize(number)} " in quoted
        for number in answers._NUMBER.findall(answers._STATUS_OR_FORM_NAME.sub(" ", text))
    )


def _points(items: object, source: str, limit: int) -> list[Point]:
    found = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or not isinstance(item.get("text"), str) or not isinstance(item.get("quote"), str):
            continue
        text = answers._HYPHENS.sub("-", item["text"]).strip()
        quote = answers._HYPHENS.sub("-", item["quote"]).strip()
        # The quote is real, its figures are the point's figures, and the point names no status the source doesn't.
        if text and quote_found(quote, source) and _numbers_backed(text, quote) and answers.names_every_status(text, source):
            found.append(Point(text, quote))
        if len(found) == limit:
            break
    return found


def stage_points(to_stage: str, note: str) -> tuple[list[str], list[str]]:
    """The stage in plain words, and the don'ts that follow from it, written by code from the tracker."""
    if to_stage == rule_tracker.PROPOSED:
        return [f"{note} Nothing changes unless a final rule is published."], [
            "Don't act as if this proposal is already law. It may change or never take effect."]
    if to_stage == rule_tracker.FINAL_NOT_EFFECTIVE:
        return [f"{note} Until then, the rules in place today still apply."], [
            "Don't treat this rule as in effect before its effective date."]
    if to_stage == rule_tracker.BLOCKED:
        return [note], ["Don't rely on this rule while the court order stands. Orders can change, so check again before acting."]
    if to_stage == rule_tracker.UNCLEAR:
        return [note], ["Don't act on this change until its status is clear. Ask your DSO or an immigration attorney."]
    return [note], []


def explain(title: str, citation: str, to_stage: str, note: str, source: str, status_types: list[tuple[str, str]]) -> Explanation:
    """One model call. Raises ai.AIUnavailable if the model can't be reached."""
    stage_text, stage_donts = stage_points(to_stage, note)
    explanation = Explanation(stage=stage_text, stage_donts=stage_donts)
    if source.strip():
        listing = "\n".join(f"{code}: {name}" for code, name in status_types)
        reply = ai.text_json(PROMPT.format(
            title=title, citation=citation, stage=f"{rule_tracker.STAGE_LABELS.get(to_stage, to_stage)}. {note}",
            source=source, statuses=listing, summary=MAX_SUMMARY, actions=MAX_ACTIONS,
        ), max_tokens=2500)
        known = {code for code, _ in status_types}
        for item in reply.get("statuses") if isinstance(reply.get("statuses"), list) else []:
            if not isinstance(item, dict):
                continue
            code, quote = str(item.get("code", "")).strip().upper(), answers._HYPHENS.sub("-", str(item.get("quote", ""))).strip()
            if code in known and code not in {c for c, _ in explanation.statuses} and quote_found(quote, source) and names_status(code, quote):
                explanation.statuses.append((code, quote))
        explanation.summary = _points(reply.get("summary"), source, MAX_SUMMARY)
        explanation.do = _points(reply.get("do"), source, MAX_ACTIONS)
        explanation.dont = _points(reply.get("dont"), source, MAX_ACTIONS)
    return explanation


def excerpt(body: str) -> str:
    """The part of a Federal Register document a reader needs: from its summary, through its dates, onward."""
    start = body.find("SUMMARY:")
    return body[start if start >= 0 else 0:][:EXCERPT_CHARACTERS].strip()


def affects(change_statuses: list[str], person_statuses: list[str], names: dict[str, str]) -> bool:
    """Whether a change names one of the person's statuses. Person statuses come from their documents, so they
    read F-1 or H-1B, or a printed name like "Asylee". F-1 matches F-1-OPT both ways, because a document saying
    F-1 can't tell us whether the person is on OPT."""
    for person in person_statuses:
        person = person.strip().upper()
        for code in change_statuses:
            if person in (code, names.get(code, "").upper()) or code.startswith(f"{person}-") or person.startswith(f"{code}-"):
                return True
    return False


_PENDING = """
select c.id, c.rule_title, c.citation, c.document_title, c.to_stage, c.note, c.source_text, s.body
from public.rule_changes c left join public.source_documents s on s.citation = c.citation and s.source_id = 'federal-register'
where c.review_status = 'pending' and c.explanation is null
order by c.detected_on, c.id limit %s
"""
_SAVE = """
update public.rule_changes set explanation = %s, statuses = %s, source_text = %s, explained_at = now() where id = %s
"""


def explain_pending(limit: int = EXPLAIN_PER_RUN, pause=time.sleep) -> int:
    """Explains changes still waiting for one. A change the model can't explain stays waiting for the next run."""
    from psycopg.types.json import Jsonb

    with admin_connection() as connection:
        rows = connection.execute(_PENDING, (limit,)).fetchall()
        status_types = connection.execute("select code, name from public.status_types order by code").fetchall()
    done = 0
    for index, (change_id, rule_title, citation, document_title, to_stage, note, stored, body) in enumerate(rows):
        source = excerpt(body) if body else stored
        if index:
            pause(SECONDS_BETWEEN_CALLS)
        try:
            found = explain(document_title or rule_title, citation, to_stage, note, source, status_types)
        except ai.AIUnavailable:
            logger.warning("change_explanation_unavailable")
            break
        with admin_connection() as connection:
            connection.execute(_SAVE, (Jsonb(found.as_json()), [code for code, _ in found.statuses], source, change_id))
        done += 1
    return done


# Delivery and history (A1.10). Everything a person sees is read under their own row-level security, which
# shows only approved changes.

SUBJECT = "An official immigration update may affect you"
HISTORY_LIMIT = 100


@dataclass
class ApprovedChange:
    id: str
    rule_id: str
    rule_title: str
    kind: str
    citation: str
    document_title: str
    url: str
    from_stage: str | None
    to_stage: str
    note: str
    published_on: object
    detected_on: object
    statuses: list[str]
    explanation: dict
    reviewed_at: object
    source_text: str = ""
    matches: bool = False
    # A later change to a rule this person already has an alert about, such as a court order lifted.
    follow_up: bool = False

    @property
    def stage_label(self) -> str:
        return rule_tracker.STAGE_LABELS.get(self.to_stage, self.to_stage)


@dataclass
class AlertSettings:
    all_changes: bool = False
    email: bool = False


_APPROVED = """
select id::text, rule_id, rule_title, kind, citation, document_title, url, from_stage, to_stage, note, published_on,
    detected_on, statuses, coalesce(explanation, '{}'::jsonb), reviewed_at, source_text
from public.rule_changes where review_status = 'approved' order by reviewed_at desc limit %s
"""


def history(connection, person_statuses: list[str], show_all: bool) -> list[ApprovedChange]:
    """Approved changes, newest first: those naming one of the person's statuses, or all of them."""
    names = dict(connection.execute("select code, name from public.status_types").fetchall())
    changes = [ApprovedChange(*row) for row in connection.execute(_APPROVED, (HISTORY_LIMIT,)).fetchall()]
    for change in changes:
        change.matches = affects(change.statuses, person_statuses, names)
    shown = [change for change in changes if show_all or change.matches]
    # Oldest first, so a rule's first alert is the original and later ones are follow-ups.
    seen = set()
    for change in reversed(shown):
        change.follow_up = change.rule_id in seen
        seen.add(change.rule_id)
    return shown


def settings_of(connection) -> AlertSettings:
    row = connection.execute("select all_changes, email from public.alert_settings").fetchone()
    return AlertSettings(*row) if row else AlertSettings()


def save_settings(user_id: str, all_changes: bool, email: bool) -> None:
    with user_transaction(user_id) as connection:
        connection.execute(
            "insert into public.alert_settings (user_id, all_changes, email, email_since, updated_at) "
            "values (%s, %s, %s, case when %s then now() end, now()) "
            "on conflict (user_id) do update set all_changes = excluded.all_changes, email = excluded.email, "
            "email_since = case when not excluded.email then null "
            "else coalesce(public.alert_settings.email_since, excluded.email_since) end, updated_at = now()",
            (user_id, all_changes, email, email),
        )


def message(count: int) -> str:
    opening = "An official update" if count == 1 else f"{count} official updates"
    return (
        f"Hello,\n\n{opening} that may affect you {'has' if count == 1 else 'have'} been checked and posted.\n\n"
        f"Log in to read {'it' if count == 1 else 'them'}, with sources: {settings.app_url.rstrip('/')}/alerts\n\n"
        "For your privacy, this email doesn't say what the update is about or which status it concerns.\n"
        "You get these because you turned on update emails. You can turn them off on the same page.\n"
    )


@dataclass
class SendSummary:
    people: int = 0
    emails_sent: int = 0
    not_sent: int = 0
    errors: list[str] = field(default_factory=list)


def notify(user_id: str, email: str) -> bool | None:
    """Emails one person about approved changes they haven't been emailed. None when there's nothing new."""
    statuses = deadlines.statuses_in(profile.saved_rows(user_id))
    with user_transaction(user_id) as connection:
        choice = settings_of(connection)
        since = connection.execute("select email_since from public.alert_settings").fetchone()[0]
        sent = {change_id for (change_id,) in connection.execute("select change_id::text from public.alerts_sent").fetchall()}
        new = [
            change for change in history(connection, statuses, choice.all_changes)
            if change.id not in sent and since and change.reviewed_at and change.reviewed_at >= since
        ]
    if not new:
        return None
    if not email_sender.send(email, SUBJECT, message(len(new))):
        return False
    with user_transaction(user_id) as connection:
        for change in new:
            connection.execute(
                "insert into public.alerts_sent (user_id, change_id) values (%s, %s) on conflict do nothing",
                (user_id, change.id),
            )
    return True


def send_emails() -> SendSummary:
    # The admin connection only lists who asked for emails. Their data is read under row-level security.
    with admin_connection() as connection:
        people = connection.execute(
            "select s.user_id::text, u.email from public.alert_settings s join auth.users u on u.id = s.user_id "
            "where s.email and u.email is not null"
        ).fetchall()
    summary = SendSummary(people=len(people))
    for user_id, email in people:
        try:
            result = notify(user_id, email)
        except Exception as error:  # One person's problem mustn't stop everyone else's emails.
            logger.error("alert_email_failed: %s", type(error).__name__)
            summary.errors.append(type(error).__name__)
            continue
        if result is True:
            summary.emails_sent += 1
        elif result is False:
            summary.not_sent += 1
    logger.info("alert_emails_finished: %s sent, %s not sent", summary.emails_sent, summary.not_sent)
    return summary


# Deadlines (A1.11). A tracked deadline rests on a regulation section and sometimes on the Federal Register
# rule that set it. A change to either is noted beside the deadline. The dates themselves come from
# data/deadline_rules.json, which a person updates after reading the change (REVIEWING-ALERTS.md), because
# working out a new deadline from a model's reading would be guessing.

DEADLINE_NOTE_DAYS = 180


def approved_changes(user_id: str) -> list[ApprovedChange]:
    with user_transaction(user_id) as connection:
        return history(connection, [], show_all=True)


def sections_named(change_citation: str, source_text: str, rule: rule_tracker.TrackedRule | None) -> set[str]:
    """CFR sections a change is about: those its own text names, and those its tracked rule is known to affect."""
    references, _ = official_references(f"{change_citation} {source_text}")
    sections = {reference for reference in references if " CFR " in reference}
    if rule is not None:
        sections.update(rule.affects)
    return sections


def touches(change_rule_id: str, change_citation: str, source_text: str, rules: list[rule_tracker.TrackedRule],
            citation: str | None, rule_citation: str | None) -> bool:
    """Whether a change concerns what a deadline rests on: the same tracked rule, or the same CFR section.
    Section matching is coarse (a change to 8 CFR 214.1 touches 214.1(l)(2)), which errs toward a note."""
    rule = next((r for r in rules if r.id == change_rule_id), None)
    if rule_citation and (rule_citation == change_citation or (rule and any(d.citation == rule_citation for d in rule.documents))):
        return True
    if not citation or " CFR " not in citation:
        return False
    return any(rule_tracker._section_matches(section, citation) for section in sections_named(change_citation, source_text, rule))


def deadline_updates(changes: list[ApprovedChange], rules: list[rule_tracker.TrackedRule], today: date) -> Callable:
    """For the tracker page: the approved changes of the last DEADLINE_NOTE_DAYS behind one deadline's source."""
    recent = [c for c in changes if c.reviewed_at and c.reviewed_at.date() >= today - timedelta(days=DEADLINE_NOTE_DAYS)]

    def updates(source) -> list[ApprovedChange]:
        if source is None:
            return []
        return [c for c in recent if touches(c.rule_id, c.citation, c.source_text, rules, source.citation, source.rule)]

    return updates


def deadlines_resting_on(change_rule_id: str, change_citation: str, source_text: str,
                         rules: list[rule_tracker.TrackedRule]) -> list[str]:
    """Labels of tracked deadline rules a change may alter, for the reviewer."""
    return [
        f"{item['id']}: {item['label']} ({item['source']['citation']})"
        for item in deadlines.rules()
        if touches(change_rule_id, change_citation, source_text, rules, item["source"].get("citation"), item["source"].get("rule"))
    ]

