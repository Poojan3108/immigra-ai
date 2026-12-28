"""The rule tracker (R1.3): one stage for each rule, worked out from its documents and shared by every feature.

Federal Register rules come in automatically, grouped by regulation identifier number (RIN). Court orders,
presidential actions, announcements and corrected effective dates come only from data/tracked_actions.json,
which a person checks, because what they do can't be read reliably from a document's data. When the
documents don't settle a stage, it's "unclear" and says why, rather than guessed.
"""
import json
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from functools import cache
from pathlib import Path

from app.dates import readable
from app.db import admin_connection, user_transaction

ACTIONS_FILE = Path(__file__).parent.parent / "data" / "tracked_actions.json"

IN_EFFECT = "in_effect"
FINAL_NOT_EFFECTIVE = "final_not_effective"
PROPOSED = "proposed"
BLOCKED = "blocked"
ANNOUNCED = "announced"
WITHDRAWN = "withdrawn"
UNCLEAR = "unclear"

STAGE_LABELS = {
    IN_EFFECT: "In effect",
    FINAL_NOT_EFFECTIVE: "Final rule, not yet effective",
    PROPOSED: "Proposed only, not law",
    BLOCKED: "Blocked by a court",
    ANNOUNCED: "Announced, but no official text yet",
    WITHDRAWN: "Withdrawn",
    UNCLEAR: "Stage unclear",
}

# Federal Register documents.
PROPOSED_RULE = "proposed_rule"
FINAL_RULE = "final_rule"
CORRECTION = "correction"
# A later notice that delays, confirms or partly withdraws a final rule. Its own effective date isn't the
# rule's, so the rule's stage is unclear until a person records the outcome.
DATE_CHANGE = "date_change"
WITHDRAWAL = "withdrawal"
# Ratifications and comment period changes, which don't change a stage.
OTHER = "other"
# Reviewed entries.
EFFECTIVE_DATE = "effective_date"
PRESIDENTIAL_ACTION = "presidential_action"
ANNOUNCEMENT = "announcement"
COURT_ORDER = "court_order"
REVIEWED_KINDS = (EFFECTIVE_DATE, PRESIDENTIAL_ACTION, ANNOUNCEMENT, COURT_ORDER, WITHDRAWAL)
_STAGE_SETTING = (PROPOSED_RULE, FINAL_RULE, DATE_CHANGE, WITHDRAWAL)

# Documents published the same day are read in this order.
_KIND_ORDER = {
    PROPOSED_RULE: 0, FINAL_RULE: 1, PRESIDENTIAL_ACTION: 1, ANNOUNCEMENT: 1, CORRECTION: 2, OTHER: 2,
    EFFECTIVE_DATE: 3, DATE_CHANGE: 3, WITHDRAWAL: 4, COURT_ORDER: 5,
}
_CORRECTION = re.compile(r"\bcorrect|technical amendment", re.IGNORECASE)
_WITHDRAWAL = re.compile(r"\bwithdraw", re.IGNORECASE)
_DATE_CHANGE = re.compile(r"effective date|\bdelay", re.IGNORECASE)
_OTHER = re.compile(r"ratification|comment period", re.IGNORECASE)


@dataclass
class RuleDocument:
    kind: str
    citation: str
    title: str
    url: str
    published_on: date
    effective_on: date | None = None
    action: str = ""
    ends_on: date | None = None
    court: str | None = None
    scope: str | None = None
    checked_by: str | None = None
    checked_on: date | None = None


@dataclass
class Stage:
    name: str
    # When the rule reached this stage, if known. For a final rule not yet effective, its publication date.
    since: date | None = None
    effective_on: date | None = None
    basis: RuleDocument | None = None
    court_orders: list[RuleDocument] = field(default_factory=list)
    # A proposal published after the rule in effect, which may change it again.
    later_proposal: RuleDocument | None = None
    note: str | None = None

    @property
    def label(self) -> str:
        return STAGE_LABELS[self.name]


@dataclass
class TrackedRule:
    id: str
    title: str
    summary: str = ""
    rins: list[str] = field(default_factory=list)
    affects: list[str] = field(default_factory=list)
    documents: list[RuleDocument] = field(default_factory=list)
    updated_at: datetime | None = None

    def stage(self, today: date) -> Stage:
        return stage_of(self.documents, today)


def classify(document: dict) -> str:
    """The kind of a Federal Register document, from its type and its stated action."""
    # Withdrawal is read from the stated action only: a proposal titled "Withdrawal of ... Designation"
    # proposes to withdraw something else.
    stated = document.get("action") or ""
    action = f"{stated} {document.get('title') or ''}"
    if document.get("correction_of"):
        return CORRECTION
    if document["type"] == "Proposed Rule":
        if _WITHDRAWAL.search(stated):
            return WITHDRAWAL
        return OTHER if _OTHER.search(stated) or _CORRECTION.search(stated) else PROPOSED_RULE
    if _OTHER.search(action):
        return OTHER
    # Checked before corrections: "partial withdrawal and correction" can still change the effective date.
    if _WITHDRAWAL.search(stated) or _DATE_CHANGE.search(action):
        return DATE_CHANGE
    return CORRECTION if _CORRECTION.search(stated) else FINAL_RULE


def _sorted(documents: list[RuleDocument]) -> list[RuleDocument]:
    return sorted(documents, key=lambda d: (d.published_on, _KIND_ORDER[d.kind]))


def _base_stage(documents: list[RuleDocument], today: date) -> Stage:
    binding = [i for i, d in enumerate(documents) if d.kind in (FINAL_RULE, PRESIDENTIAL_ACTION)]
    proposals = [d for d in documents if d.kind == PROPOSED_RULE]
    if binding:
        latest = documents[binding[-1]]
        after = documents[binding[-1] + 1:]
        later_proposals = [d for d in after if d.kind == PROPOSED_RULE]
        later_proposal = later_proposals[-1] if later_proposals else None
        effective, basis = latest.effective_on or (latest.published_on if latest.kind == PRESIDENTIAL_ACTION else None), latest
        unchecked = None
        for document in after:
            if document.kind == EFFECTIVE_DATE:
                effective, basis, unchecked = document.effective_on, document, None
            elif document.kind == DATE_CHANGE:
                unchecked = document
        if unchecked is not None:
            return Stage(UNCLEAR, basis=unchecked, later_proposal=later_proposal, note=(
                f"A later Federal Register document ({unchecked.citation}, {unchecked.action.rstrip('.')}) changed "
                "this rule's effective date or withdrew part of it, and its outcome hasn't been checked yet."
            ))
        if effective is None:
            return Stage(UNCLEAR, basis=latest, later_proposal=later_proposal,
                         note="The Federal Register lists no effective date for this rule.")
        if effective > today:
            return Stage(FINAL_NOT_EFFECTIVE, latest.published_on, effective, basis, later_proposal=later_proposal)
        return Stage(IN_EFFECT, effective, effective, basis, later_proposal=later_proposal)
    withdrawals = [d for d in documents if d.kind == WITHDRAWAL]
    # A withdrawal with no proposal found was of one published before the collection window.
    if withdrawals and (not proposals or withdrawals[-1].published_on >= proposals[-1].published_on):
        return Stage(WITHDRAWN, withdrawals[-1].published_on, basis=withdrawals[-1])
    if proposals:
        return Stage(PROPOSED, proposals[-1].published_on, basis=proposals[-1])
    announcements = [d for d in documents if d.kind == ANNOUNCEMENT]
    if announcements:
        return Stage(ANNOUNCED, announcements[-1].published_on, basis=announcements[-1])
    changes = [d for d in documents if d.kind == DATE_CHANGE]
    if changes:
        return Stage(UNCLEAR, basis=changes[-1], note=(
            f"The rule was published before the documents collected here, and a later one ({changes[-1].citation}) "
            "changed its effective date or withdrew part of it. That hasn't been checked yet."
        ))
    return Stage(UNCLEAR, note="The documents found don't show what stage this rule is at.")


def stage_of(documents: list[RuleDocument], today: date) -> Stage:
    """A court order in force overrides the stage of a final rule, with the scope it states."""
    documents = _sorted(documents)
    stage = _base_stage(documents, today)
    orders = [
        d for d in documents
        if d.kind == COURT_ORDER and d.published_on <= today and (d.ends_on is None or d.ends_on > today)
    ]
    if orders and stage.name in (IN_EFFECT, FINAL_NOT_EFFECTIVE, UNCLEAR):
        return Stage(
            BLOCKED, orders[-1].published_on, stage.effective_on, orders[-1], orders, stage.later_proposal,
            note=f"Without the court order it would be: {stage.label.lower()}.",
        )
    return stage


def _document(raw: dict, kind: str) -> RuleDocument:
    return RuleDocument(
        kind=kind,
        citation=raw["citation"],
        title=re.sub(r"\s+", " ", raw["title"]).strip(),
        url=raw["html_url"],
        published_on=date.fromisoformat(raw["publication_date"]),
        effective_on=date.fromisoformat(raw["effective_on"]) if raw.get("effective_on") else None,
        action=(raw.get("action") or "").strip(),
    )


def group_federal_register(documents: list[dict]) -> list[TrackedRule]:
    """One rule per set of RINs that proposals and final rules share. A withdrawal, correction or similar
    notice naming several RINs joins each of their rules without merging them into one. A date change is
    about one rule, so it merges like a final rule."""
    parent: dict[str, str] = {}

    def root(rin: str) -> str:
        while parent.setdefault(rin, rin) != rin:
            rin = parent[rin]
        return rin

    kinds = {raw["document_number"]: classify(raw) for raw in documents}
    for raw in documents:
        rins = sorted(set(raw.get("regulation_id_numbers") or []))
        for rin in rins:
            root(rin)
        if kinds[raw["document_number"]] in (PROPOSED_RULE, FINAL_RULE, DATE_CHANGE):
            for rin in rins[1:]:
                first, other = root(rins[0]), root(rin)
                if first != other:
                    parent[max(first, other)] = min(first, other)

    members: dict[str, list[str]] = {}
    for rin in list(parent):
        members.setdefault(root(rin), []).append(rin)

    rules: dict[str, TrackedRule] = {}
    for raw in sorted(documents, key=lambda r: r["publication_date"]):
        kind = kinds[raw["document_number"]]
        rins = raw.get("regulation_id_numbers") or []
        # A proposal, final rule or date change has one root by now. Other notices may name several rules.
        for key in sorted({root(rin) for rin in rins}) or [raw["citation"]]:
            rule = rules.setdefault(key, TrackedRule(id=key, title="", rins=sorted(members.get(key, []))))
            rule.documents.append(_document(raw, kind))
            if kind in (PROPOSED_RULE, FINAL_RULE) or not rule.title:
                rule.title = rule.documents[-1].title
                rule.summary = re.sub(r"\s+", " ", raw.get("abstract") or "").strip()
    # Only corrections or ratifications found means the rule itself is older than the window, and they say
    # nothing about its stage.
    return [rule for rule in rules.values() if any(d.kind in _STAGE_SETTING for d in rule.documents)]


@cache
def reviewed_actions() -> list[dict]:
    return json.loads(ACTIONS_FILE.read_text(encoding="utf-8"))["actions"]


def _reviewed_document(entry: dict) -> RuleDocument:
    def day(key: str) -> date | None:
        return date.fromisoformat(entry[key]) if entry.get(key) else None

    return RuleDocument(
        kind=entry["kind"], citation=entry["citation"], title=entry["title"], url=entry["url"],
        published_on=day("date"), effective_on=day("effective_on"), action=entry.get("action", ""),
        ends_on=day("ends_on"), court=entry.get("court"), scope=entry.get("scope"),
        checked_by=entry["checked_by"], checked_on=day("checked_on"),
    )


def apply_reviewed(rules: list[TrackedRule], actions: list[dict]) -> list[TrackedRule]:
    """Adds checked entries to the rule they name, by RIN, Federal Register citation or id. An entry no
    one has checked yet is left out, so nothing unreviewed reaches users."""
    by_name: dict[str, TrackedRule] = {}
    for rule in rules:
        for name in [rule.id, *rule.rins, *(d.citation for d in rule.documents)]:
            by_name.setdefault(name, rule)
    for entry in actions:
        if not entry.get("checked_by") or not entry.get("checked_on"):
            continue
        rule = by_name.get(entry["rule"])
        if rule is None:
            rule = TrackedRule(id=entry["rule"], title=entry.get("rule_title") or entry["title"])
            rules.append(rule)
            by_name[rule.id] = rule
        rule.documents.append(_reviewed_document(entry))
        rule.affects.extend(section for section in entry.get("affects", []) if section not in rule.affects)
    return rules


def describe(stage: Stage) -> str:
    """The stage in a sentence, with its dates and, for a court order, its scope and when it was checked."""
    if stage.name == BLOCKED:
        order = stage.basis
        text = f"Blocked by a court: {order.court}, {order.title}, {readable(order.published_on)}."
        if order.scope:
            text += f" {order.scope}"
        if order.checked_on:
            text += f" Last checked {readable(order.checked_on)}."
        return text
    if stage.name == IN_EFFECT:
        text = f"In effect since {readable(stage.since)}."
    elif stage.name == FINAL_NOT_EFFECTIVE:
        text = f"Final rule, takes effect {readable(stage.effective_on)}."
    elif stage.name == PROPOSED:
        text = f"Proposed only, not law. Proposed {readable(stage.since)}."
    elif stage.name == WITHDRAWN:
        text = f"Withdrawn {readable(stage.since)}."
    elif stage.name == ANNOUNCED:
        text = f"Announced {readable(stage.since)}, with no official rule text yet."
    else:
        text = f"Stage unclear. {stage.note}"
    if stage.later_proposal:
        text += f" A later proposal ({stage.later_proposal.citation}) may change it."
    return text


def _section_matches(affected: str, citation: str) -> bool:
    return affected == citation or affected.startswith(f"{citation}(") or citation.startswith(f"{affected}(")


def for_citation(rules: list[TrackedRule], citation: str) -> TrackedRule | None:
    """The rule a Federal Register document belongs to."""
    return next((rule for rule in rules if any(d.citation == citation for d in rule.documents)), None)


def blocks_on(rules: list[TrackedRule], citation: str, today: date) -> list[tuple[TrackedRule, Stage]]:
    """Blocked rules that a reviewed entry says change this section, such as 8 CFR 214.2."""
    found = []
    for rule in rules:
        if any(_section_matches(section, citation) for section in rule.affects):
            stage = rule.stage(today)
            if stage.name == BLOCKED:
                found.append((rule, stage))
    return found


def warnings(rules: list[TrackedRule], citations: list[str | None], today: date) -> list[str]:
    """Notes for something that relies on these citations being law in effect, such as a deadline: a court
    order on the section, or a tracked rule that isn't in effect."""
    found = []
    for citation in filter(None, citations):
        for rule, stage in blocks_on(rules, citation, today):
            found.append(f"A court order affects {rule.title.rstrip('.')}. {describe(stage)}")
        rule = for_citation(rules, citation)
        if rule is not None and rule.stage(today).name != IN_EFFECT:
            found.append(f"{citation}: {describe(rule.stage(today))}")
    return list(dict.fromkeys(found))


_LOAD_RULES ="select id, title, summary, rins, affects, updated_at from public.rules"
_LOAD_DOCUMENTS = """
select rule_id, kind, citation, title, url, published_on, effective_on, action, ends_on, court, scope,
    checked_by, checked_on
from public.rule_documents order by rule_id, position
"""


def read(connection) -> list[TrackedRule]:
    rules = {
        rule_id: TrackedRule(rule_id, title, summary, list(rins), list(affects), updated_at=updated_at)
        for rule_id, title, summary, rins, affects, updated_at in connection.execute(_LOAD_RULES).fetchall()
    }
    for rule_id, *values in connection.execute(_LOAD_DOCUMENTS).fetchall():
        rules[rule_id].documents.append(RuleDocument(*values))
    return list(rules.values())


def load(user_id: str) -> list[TrackedRule]:
    with user_transaction(user_id) as connection:
        return read(connection)


_INSERT_RULE = "insert into public.rules (id, title, summary, rins, affects, updated_at) values (%s, %s, %s, %s, %s, %s)"
_INSERT_DOCUMENT = """
insert into public.rule_documents (rule_id, position, kind, citation, title, action, url, published_on,
    effective_on, ends_on, court, scope, checked_by, checked_on)
values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""


def build(documents: list[dict]) -> list[TrackedRule]:
    return apply_reviewed(group_federal_register(documents), reviewed_actions())


def save(documents: list[dict], connection=None) -> list[TrackedRule]:
    """Replaces the whole tracker in one transaction, so a reader never sees it half updated. Batch jobs
    only, because it uses the admin connection."""
    rules = build(documents)
    updated_at = datetime.now(UTC)
    if connection is None:
        with admin_connection() as own:
            _write(own, rules, updated_at)
    else:
        _write(connection, rules, updated_at)
    return rules


def _write(connection, rules: list[TrackedRule], updated_at: datetime) -> None:
    with connection.cursor() as cursor:
        cursor.execute("delete from public.rules")
        cursor.executemany(_INSERT_RULE, [(r.id, r.title, r.summary, r.rins, r.affects, updated_at) for r in rules])
        cursor.executemany(_INSERT_DOCUMENT, [
            (r.id, position, d.kind, d.citation, d.title, d.action, d.url, d.published_on, d.effective_on,
             d.ends_on, d.court, d.scope, d.checked_by, d.checked_on)
            for r in rules for position, d in enumerate(r.documents)
        ])
