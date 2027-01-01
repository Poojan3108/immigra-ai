from datetime import date

import pytest

from app import rule_tracker as rt

TODAY = date(2026, 11, 3)


def _raw(citation, kind="Rule", published="2026-07-17", effective=None, rins=("1653-AA95",), action="Final rule.",
         title="Establishing a Fixed Time Period of Admission", correction_of=None):
    return {
        "citation": citation, "type": kind, "publication_date": published, "effective_on": effective,
        "regulation_id_numbers": list(rins), "action": action, "title": title, "correction_of": correction_of,
        "document_number": citation.replace(" ", ""), "html_url": f"https://www.federalregister.gov/d/{citation}",
        "abstract": "Summary.",
    }


def _doc(kind, published, effective=None, citation="x", **extra):
    return rt.RuleDocument(kind, citation, "Title", "https://example.gov", published, effective, **extra)


def _order(published=date(2026, 9, 14), ends_on=None):
    return _doc(rt.COURT_ORDER, published, citation="No. 1:26-cv-13799", ends_on=ends_on,
                court="US District Court for the District of Massachusetts", scope="Nationwide.",
                checked_on=date(2026, 11, 3))


@pytest.mark.parametrize(("raw", "kind"), [
    (_raw("a", "Proposed Rule", action="Notice of proposed rulemaking (NPRM)."), rt.PROPOSED_RULE),
    (_raw("a", action="Interim final rule; request for comments."), rt.FINAL_RULE),
    (_raw("a", action="Temporary rule."), rt.FINAL_RULE),
    (_raw("a", action="Correcting amendment."), rt.CORRECTION),
    (_raw("a", action="Final rule; technical amendment."), rt.CORRECTION),
    (_raw("a", action=None, correction_of="https://www.federalregister.gov/api/v1/documents/2026-15190"), rt.CORRECTION),
    (_raw("a", action="Interim final rule with request for comments.", title="Security Bars and Processing; Delay of Effective Date"), rt.DATE_CHANGE),
    (_raw("a", action="Final rule; partial withdrawal and correction.", title="Security Bars; Confirmation of Effective Date"), rt.DATE_CHANGE),
    (_raw("a", action="Interim final rule; correcting amendments."), rt.CORRECTION),
    (_raw("a", "Proposed Rule", action="Proposed rule; withdrawal.", title="Withdrawal of Notices of Proposed Rulemaking"), rt.WITHDRAWAL),
    (_raw("a", action="Ratification.", title="Ratification of Department Action"), rt.OTHER),
    (_raw("a", action="Interim final rule; extension of comment period."), rt.OTHER),
    (_raw("a", "Proposed Rule", action="Proposed rule; extension of comment period."), rt.OTHER),
])
def test_federal_register_documents_are_classified_by_their_stated_action(raw, kind):
    assert rt.classify(raw) == kind


def test_final_rule_whose_date_has_passed_is_in_effect_from_that_date():
    stage = rt.stage_of([_doc(rt.PROPOSED_RULE, date(2025, 8, 28)), _doc(rt.FINAL_RULE, date(2026, 7, 17), date(2026, 9, 15))], TODAY)

    assert (stage.name, stage.since) == (rt.IN_EFFECT, date(2026, 9, 15))


def test_final_rule_with_a_future_date_is_not_yet_effective():
    stage = rt.stage_of([_doc(rt.FINAL_RULE, date(2026, 9, 30), date(2026, 11, 30))], TODAY)

    assert (stage.name, stage.effective_on) == (rt.FINAL_NOT_EFFECTIVE, date(2026, 11, 30))


def test_rule_changes_stage_on_its_effective_date_without_a_refresh():
    documents = [_doc(rt.FINAL_RULE, date(2026, 9, 30), date(2026, 11, 30))]

    assert rt.stage_of(documents, date(2026, 11, 29)).name == rt.FINAL_NOT_EFFECTIVE
    assert rt.stage_of(documents, date(2026, 11, 30)).name == rt.IN_EFFECT


def test_a_proposal_alone_is_proposed_and_a_later_withdrawal_ends_it():
    proposal = _doc(rt.PROPOSED_RULE, date(2024, 2, 1))

    assert rt.stage_of([proposal], TODAY).name == rt.PROPOSED
    assert rt.stage_of([proposal, _doc(rt.WITHDRAWAL, date(2024, 12, 31))], TODAY).name == rt.WITHDRAWN


def test_a_final_rule_without_an_effective_date_is_unclear_not_assumed_in_effect():
    stage = rt.stage_of([_doc(rt.FINAL_RULE, date(2026, 1, 20))], TODAY)

    assert stage.name == rt.UNCLEAR
    assert "no effective date" in stage.note


def test_an_unchecked_delay_makes_the_stage_unclear_until_a_checked_date_is_recorded():
    documents = [
        _doc(rt.FINAL_RULE, date(2024, 12, 18), date(2025, 1, 17)),
        _doc(rt.DATE_CHANGE, date(2024, 12, 27), date(2025, 1, 27), citation="89 FR 105386", action="Delay of effective date."),
    ]

    stage = rt.stage_of(documents, TODAY)
    assert stage.name == rt.UNCLEAR
    assert "89 FR 105386" in stage.note

    checked = rt.stage_of([*documents, _doc(rt.EFFECTIVE_DATE, date(2025, 12, 30), date(2026, 12, 1))], TODAY)
    assert (checked.name, checked.effective_on) == (rt.FINAL_NOT_EFFECTIVE, date(2026, 12, 1))


def test_corrections_and_ratifications_dont_change_the_stage():
    documents = [
        _doc(rt.FINAL_RULE, date(2026, 5, 11), date(2026, 7, 10)),
        _doc(rt.CORRECTION, date(2026, 6, 30)),
        _doc(rt.OTHER, date(2026, 8, 1)),
    ]

    assert rt.stage_of(documents, TODAY).name == rt.IN_EFFECT


def test_a_court_order_in_force_blocks_a_final_rule_and_keeps_its_scope():
    documents = [_doc(rt.FINAL_RULE, date(2026, 7, 17), date(2026, 9, 15)), _order()]

    stage = rt.stage_of(documents, TODAY)

    assert stage.name == rt.BLOCKED
    assert stage.basis.scope == "Nationwide."
    assert "in effect" in stage.note
    assert "Nationwide." in rt.describe(stage)
    assert "Last checked" in rt.describe(stage)


def test_a_court_order_counts_only_while_it_applies():
    final = _doc(rt.FINAL_RULE, date(2026, 7, 17), date(2026, 9, 15))

    assert rt.stage_of([final, _order()], date(2026, 9, 13)).name == rt.FINAL_NOT_EFFECTIVE
    assert rt.stage_of([final, _order(ends_on=date(2026, 10, 1))], TODAY).name == rt.IN_EFFECT


def test_a_court_order_doesnt_turn_a_proposal_into_a_blocked_rule():
    assert rt.stage_of([_doc(rt.PROPOSED_RULE, date(2026, 1, 1)), _order()], TODAY).name == rt.PROPOSED


def test_an_announcement_without_rule_text_is_announced_and_a_proposal_outranks_it():
    announcement = _doc(rt.ANNOUNCEMENT, date(2026, 9, 23))

    assert rt.stage_of([announcement], TODAY).name == rt.ANNOUNCED
    assert rt.stage_of([announcement, _doc(rt.PROPOSED_RULE, date(2026, 10, 1))], TODAY).name == rt.PROPOSED


def test_a_proposal_after_the_rule_in_effect_is_shown_as_a_possible_change():
    stage = rt.stage_of([
        _doc(rt.FINAL_RULE, date(2025, 1, 1), date(2025, 2, 1)),
        _doc(rt.PROPOSED_RULE, date(2026, 9, 11), citation="91 FR 57807"),
    ], TODAY)

    assert stage.name == rt.IN_EFFECT
    assert "91 FR 57807" in rt.describe(stage)


def test_proposals_and_final_rules_sharing_a_rin_are_one_rule():
    rules = rt.group_federal_register([
        _raw("90 FR 1", "Proposed Rule", published="2025-08-28", action="Proposed rule."),
        _raw("91 FR 44976", effective="2026-09-15"),
        _raw("91 FR 2", published="2026-08-01", rins=("1615-ZZ01",), title="Unrelated"),
    ])

    by_id = {rule.id: rule for rule in rules}
    assert set(by_id) == {"1653-AA95", "1615-ZZ01"}
    assert [d.citation for d in by_id["1653-AA95"].documents] == ["90 FR 1", "91 FR 44976"]
    assert by_id["1653-AA95"].stage(TODAY).name == rt.IN_EFFECT


def test_a_joint_rule_merges_its_rins_but_a_withdrawal_naming_many_rules_doesnt():
    rules = rt.group_federal_register([
        _raw("90 FR 27439", published="2025-06-27", effective="2025-06-27", rins=("1125-AB36", "1653-AA96")),
        _raw("89 FR 1", "Proposed Rule", published="2024-01-01", rins=("1615-AA01",), action="Proposed rule."),
        _raw("89 FR 2", "Proposed Rule", published="2024-02-01", rins=("1615-AA02",), action="Proposed rule."),
        _raw("89 FR 107044", "Proposed Rule", published="2024-12-31", rins=("1615-AA01", "1615-AA02"),
             action="Proposed rule; withdrawal.", title="Withdrawal of Notices of Proposed Rulemaking"),
    ])

    by_id = {rule.id: rule for rule in rules}
    assert set(by_id) == {"1125-AB36", "1615-AA01", "1615-AA02"}
    assert by_id["1125-AB36"].rins == ["1125-AB36", "1653-AA96"]
    assert by_id["1615-AA01"].stage(TODAY).name == rt.WITHDRAWN
    assert by_id["1615-AA02"].stage(TODAY).name == rt.WITHDRAWN


def test_a_proposal_titled_withdrawal_of_something_else_is_still_a_proposal():
    raw = _raw("91 FR 54249", "Proposed Rule", action="Notice of proposed rulemaking.",
               title="Withdrawal of International Airport Designation of Chalk Seaplane Base")

    assert rt.classify(raw) == rt.PROPOSED_RULE


def test_corrections_alone_are_dropped_and_a_withdrawal_alone_is_withdrawn():
    rules = rt.group_federal_register([
        _raw("90 FR 5519", rins=("1615-AC68",), action="Correcting amendment.", effective="2025-01-17"),
        _raw("90 FR 42309", rins=("1615-AC49",), action="Ratification.", title="Ratification of Department Action"),
        _raw("90 FR 43948", "Proposed Rule", rins=("1125-AB01",), action="Withdrawal of rulemaking actions."),
    ])

    assert [(rule.id, rule.stage(TODAY).name) for rule in rules] == [("1125-AB01", rt.WITHDRAWN)]


def test_an_older_rule_known_only_from_a_later_delay_is_unclear_and_says_why():
    rules = rt.group_federal_register([_raw(
        "89 FR 105386", rins=("1615-AC57",), published="2024-12-27", effective="2025-01-27",
        action="Interim final rule with request for comments.", title="Security Bars and Processing; Delay of Effective Date",
    )])

    stage = rules[0].stage(TODAY)
    assert stage.name == rt.UNCLEAR
    assert "89 FR 105386" in stage.note


def test_a_document_without_a_rin_is_its_own_rule():
    rules = rt.group_federal_register([_raw("91 FR 1059", rins=(), effective="2026-03-01", title="Premium Processing Fees")])

    assert [(rule.id, rule.title) for rule in rules] == [("91 FR 1059", "Premium Processing Fees")]


def _entry(**changes):
    entry = {
        "rule": "1653-AA95", "kind": "court_order", "citation": "No. 1:26-cv-13799", "title": "Case v. DHS",
        "url": "https://www.govinfo.gov/app/details/x", "date": "2026-09-14", "court": "D. Mass.",
        "scope": "Nationwide.", "affects": ["8 CFR 214.2"], "checked_by": "Reviewer", "checked_on": "2026-11-03",
    }
    return {**entry, **changes}


def test_reviewed_entry_joins_its_rule_by_rin_and_blocks_it():
    rules = rt.apply_reviewed(rt.group_federal_register([_raw("91 FR 44976", effective="2026-09-15")]), [_entry()])

    assert len(rules) == 1
    assert rules[0].stage(TODAY).name == rt.BLOCKED
    assert rules[0].affects == ["8 CFR 214.2"]


def test_unchecked_entry_never_reaches_the_tracker():
    rules = rt.apply_reviewed(rt.group_federal_register([_raw("91 FR 44976", effective="2026-09-15")]), [_entry(checked_by="")])

    assert rules[0].stage(TODAY).name == rt.IN_EFFECT


def test_reviewed_entry_for_an_untracked_action_creates_its_own_rule():
    rules = rt.apply_reviewed([], [_entry(
        rule="proclamation-h1b-2026", rule_title="Restriction on Entry of Certain Nonimmigrant Workers",
        kind="presidential_action", effective_on="2026-09-21", affects=[],
    )])

    assert rules[0].title == "Restriction on Entry of Certain Nonimmigrant Workers"
    assert (rules[0].stage(TODAY).name, rules[0].stage(TODAY).since) == (rt.IN_EFFECT, date(2026, 9, 21))


def test_blocks_on_matches_a_section_and_its_paragraphs():
    rules = rt.apply_reviewed(rt.group_federal_register([_raw("91 FR 44976", effective="2026-09-15")]), [_entry(affects=["8 CFR 214.2(f)"])])

    assert [rule.id for rule, _ in rt.blocks_on(rules, "8 CFR 214.2", TODAY)] == ["1653-AA95"]
    assert rt.blocks_on(rules, "8 CFR 214.20", TODAY) == []
    assert rt.for_citation(rules, "91 FR 44976").id == "1653-AA95"


REQUIRED = {"rule", "kind", "citation", "title", "url", "date", "checked_by", "checked_on"}


def test_reviewed_file_entries_are_complete_and_valid():
    for entry in rt.reviewed_actions():
        assert REQUIRED <= set(entry), entry["citation"]
        assert entry["kind"] in rt.REVIEWED_KINDS
        assert entry["url"].startswith("https://")
        date.fromisoformat(entry["date"])
        for key in ("effective_on", "ends_on", "checked_on"):
            if entry.get(key):
                date.fromisoformat(entry[key])
        if entry["kind"] == rt.COURT_ORDER:
            assert entry.get("court") and entry.get("scope"), entry["citation"]
        if entry["kind"] in (rt.PRESIDENTIAL_ACTION, rt.EFFECTIVE_DATE):
            assert entry.get("effective_on"), entry["citation"]


@pytest.mark.integration
def test_stored_tracker_holds_the_rules_deadlines_rely_on():
    import uuid

    rules = rt.load(str(uuid.uuid4()))

    rule = rt.for_citation(rules, "91 FR 44976")
    assert rule is not None and "1653-AA95" in rule.rins
    assert rule.stage(TODAY).name in (rt.IN_EFFECT, rt.BLOCKED)
    # Every stage the tracker can't settle says why, rather than guessing.
    for rule in rules:
        stage = rule.stage(TODAY)
        assert stage.name != rt.UNCLEAR or stage.note, rule.id


@pytest.mark.integration
def test_signed_in_users_can_read_the_tracker_but_not_change_it():
    import uuid

    import psycopg

    from app.db import user_transaction

    with user_transaction(str(uuid.uuid4())) as connection:
        assert connection.execute("select count(*) from public.rule_documents").fetchone()[0] > 0
    for statement in ("delete from public.rules", "update public.rule_documents set scope = 'x'"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with user_transaction(str(uuid.uuid4())) as connection:
                connection.execute(statement)


def test_court_search_uses_the_specific_start_of_a_rules_title():
    from scripts.list_tracker_candidates import title_phrase

    title = "Establishing a Fixed Time Period of Admission and an Extension of Stay Procedure for Nonimmigrant Academic Students"
    assert title_phrase(title) == "Establishing a Fixed Time Period of Admission and"
    assert title_phrase('Security Bars and "Processing"; Delay of Effective Date') == "Security Bars and Processing"
    assert title_phrase("Visas: Visa Bond Pilot Program") == "Visa Bond Pilot Program"
