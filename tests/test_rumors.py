import re
from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient

from app import ai, auth, profile, rule_tracker, rumors, search
from app.main import ACCESS_COOKIE, app

TODAY = date(2026, 11, 3)
LAW = search.Passage(
    "8 CFR 214.2", "Special requirements", "https://www.ecfr.gov/current/title-8/section-214.2", "in_effect",
    date(2026, 10, 14), "An F-1 student who has completed a course of study has 30 days to depart the United States.", 1.0,
)
PENDING = search.Passage(
    "91 FR 64566", "Optional Practical Training Fees", "https://www.federalregister.gov/d/2026-1", "proposed",
    date(2026, 10, 8), "DHS proposes to establish a new fee for students who apply for practical training.", 0.5,
)
LAW_QUOTE = "has 30 days to depart the United States"
PENDING_QUOTE = "proposes to establish a new fee for students"
FORWARD = "URGENT!! F-1 students now get only 30 days to leave after graduation. Also OPT will cost money soon. Share!!"


def _raw(citation, title, effective=None, kind="Rule", rin="1653-AA95", action="Final rule.", published="2026-07-17"):
    return {
        "citation": citation, "type": kind, "publication_date": published, "effective_on": effective,
        "regulation_id_numbers": [rin], "action": action, "title": title, "document_number": "2026-15190",
        "html_url": "https://www.federalregister.gov/documents/2026/07/17/2026-15190/x", "abstract": "",
    }


def _court_order(affects=("8 CFR 214.2",)):
    return {
        "rule": "1653-AA95", "kind": "court_order", "citation": "No. 1:26-cv-13799", "title": "Presidents' Alliance v. DHS",
        "url": "https://www.govinfo.gov/app/details/x", "date": "2026-09-14", "court": "D. Mass.",
        "scope": "Nationwide, whole rule.", "affects": list(affects), "checked_by": "Reviewer", "checked_on": "2026-11-03",
    }


@pytest.fixture
def fake(monkeypatch):
    state = {"split": {}, "judge": {}, "prompts": [], "rules": [], "law": [LAW], "pending": [PENDING]}

    def fake_text_json(prompt, max_tokens=3000):
        state["prompts"].append(prompt)
        reply = state["split"] if prompt.startswith("You split") else state["judge"]
        if isinstance(reply, Exception):
            raise reply
        return reply

    def fake_search(user_id, question, limit=8, statuses=search.IN_EFFECT):
        return state["pending"] if statuses == search.PENDING else state["law"]

    monkeypatch.setattr(ai, "text_json", fake_text_json)
    monkeypatch.setattr(search, "search", fake_search)
    monkeypatch.setattr(rule_tracker, "load", lambda user_id: state["rules"])
    return state


def _claims(*items, more=False, kind="now", search_words=""):
    return {
        "claims": [{"original": o, "claim": c, "checkable": k, "kind": kind, "search": search_words} for o, c, k in items],
        "more_claims": more,
    }


def _judge(*results):
    return {"results": [{"claim": claim, "evidence": evidence} for claim, evidence in results]}


def _evidence(source, relation, quote):
    return {"source": source, "relation": relation, "quote": quote}


def _check(text=FORWARD, rows=()):
    return rumors.check("user-1", text, list(rows), TODAY)


ONE_CLAIM = ("F-1 students now get only 30 days to leave after graduation",
             "F-1 students have 30 days to leave the US after finishing their program.", True)


def test_partly_true_forward_gets_a_verdict_per_claim(fake):
    fake["split"] = _claims(ONE_CLAIM, ("OPT will cost money soon", "There will be a fee for OPT.", True))
    fake["judge"] = _judge(
        ("C1", [_evidence("C1-S1", "supports", LAW_QUOTE)]),
        ("C2", [_evidence("C2-S2", "supports", PENDING_QUOTE)]),
    )

    result = _check()

    assert [c.verdict for c in result.claims] == [rumors.CONFIRMED, rumors.PROPOSED]
    assert result.claims[0].evidence[0].citation == "8 CFR 214.2"
    assert result.claims[1].evidence[0].citation == "91 FR 64566"


def test_claim_whose_words_arent_in_the_text_is_dropped(fake):
    fake["split"] = _claims(ONE_CLAIM, ("H-1B holders must leave in 10 days", "H-1B holders must leave in 10 days.", True))
    fake["judge"] = _judge()

    assert [c.original for c in _check().claims] == [ONE_CLAIM[0]]


def test_original_words_are_matched_ignoring_case_and_punctuation(fake):
    fake["split"] = _claims(("urgent f-1 students now get only 30 days", "F-1 students get 30 days.", True))

    assert len(_check().claims) == 1


def test_supported_by_law_a_court_has_blocked_is_blocked_not_confirmed(fake):
    fake["split"] = _claims(ONE_CLAIM)
    fake["judge"] = _judge(("C1", [_evidence("C1-S1", "supports", LAW_QUOTE)]))
    fake["rules"] = rule_tracker.apply_reviewed(
        rule_tracker.group_federal_register([_raw("91 FR 44976", "Establishing a Fixed Time Period of Admission", "2026-09-15")]),
        [_court_order()],
    )

    claim = _check().claims[0]

    assert claim.verdict == rumors.BLOCKED
    assert "Nationwide, whole rule." in claim.evidence[0].stage_note


def test_contradicted_by_law_in_effect_with_no_support_is_false(fake):
    fake["split"] = _claims(("graduates get 60 days", "F-1 students get 60 days to leave.", True))
    fake["judge"] = _judge(("C1", [_evidence("C1-S1", "contradicts", LAW_QUOTE)]))

    claim = _check("F-1 graduates get 60 days!").claims[0]

    assert (claim.verdict, claim.reason) == (rumors.FALSE_OR_UNVERIFIABLE, rumors.FALSE)


def test_contradicted_only_by_blocked_law_is_unverifiable_not_false(fake):
    fake["split"] = _claims(("graduates get 60 days", "F-1 students get 60 days to leave.", True))
    fake["judge"] = _judge(("C1", [_evidence("C1-S1", "contradicts", LAW_QUOTE)]))
    fake["rules"] = rule_tracker.apply_reviewed(
        rule_tracker.group_federal_register([_raw("91 FR 44976", "Establishing a Fixed Time Period of Admission", "2026-09-15")]),
        [_court_order()],
    )

    claim = _check("F-1 graduates get 60 days!").claims[0]

    assert (claim.verdict, claim.reason) == (rumors.FALSE_OR_UNVERIFIABLE, rumors.UNVERIFIABLE)


def test_no_evidence_is_unverifiable(fake):
    fake["split"] = _claims(ONE_CLAIM)
    fake["judge"] = _judge(("C1", []))

    claim = _check().claims[0]

    assert (claim.verdict, claim.reason) == (rumors.FALSE_OR_UNVERIFIABLE, rumors.UNVERIFIABLE)


def test_opinion_or_event_isnt_checked_against_rules(fake):
    fake["split"] = _claims(("Share!!", "People should share this.", False))
    fake["judge"] = _judge()

    result = _check()

    assert result.claims[0].reason == rumors.NOT_A_RULE
    # Nothing to judge, so only the splitting call is made.
    assert len(fake["prompts"]) == 1


def test_quote_not_in_the_passage_doesnt_count(fake):
    fake["split"] = _claims(ONE_CLAIM)
    fake["judge"] = _judge(("C1", [_evidence("C1-S1", "supports", "has 60 days to depart the United States")]))

    claim = _check().claims[0]

    assert claim.evidence == []
    assert claim.reason == rumors.UNVERIFIABLE


def test_evidence_about_another_status_doesnt_support_the_claim(fake):
    fake["split"] = _claims(("J-1 visitors get 30 days", "J-1 exchange visitors have 30 days to leave.", True))
    fake["judge"] = _judge(("C1", [_evidence("C1-S1", "supports", LAW_QUOTE)]))

    assert _check("J-1 visitors get 30 days").claims[0].evidence == []


def test_evidence_from_another_claims_list_is_ignored(fake):
    fake["split"] = _claims(ONE_CLAIM, ("OPT will cost money soon", "There will be a fee for OPT.", True))
    fake["judge"] = _judge(("C2", [_evidence("C1-S1", "supports", LAW_QUOTE)]))

    assert _check().claims[1].evidence == []


def test_tracked_final_rule_not_yet_effective_gives_that_verdict(fake):
    fake["law"], fake["pending"] = [], []
    fake["split"] = _claims(("EB-5 fees are going up", "USCIS is raising EB-5 fees.", True))
    fake["rules"] = rule_tracker.group_federal_register([_raw(
        "91 FR 61940", "U.S. Citizenship and Immigration Services Employment-Based Immigrant Visa, Fifth Preference (EB-5) Fee Rule",
        "2026-11-30", rin="1615-AC93", published="2026-09-30",
    )])
    fake["judge"] = _judge(("C1", [_evidence("C1-S1", "supports", "Employment-Based Immigrant Visa, Fifth Preference (EB-5) Fee Rule")]))

    claim = _check("EB-5 fees are going up (EB-5 fee rule from USCIS)").claims[0]

    assert claim.verdict == rumors.FINAL_NOT_EFFECTIVE
    assert "November 30, 2026" in claim.evidence[0].stage_note


def test_reviewed_announcement_gives_announced(fake):
    fake["law"], fake["pending"] = [], []
    fake["split"] = _claims(("H-1B petitions get a new program integrity review", "H-1B petitions will get a new integrity review.", True))
    fake["rules"] = rule_tracker.apply_reviewed([], [{
        "rule": "eo-h1b-integrity", "kind": "announcement", "citation": "91 FR 60501",
        "title": "Enhancing Program Integrity and Interagency Coordination in the Administration of the H-1B Nonimmigrant Visa Program",
        "url": "https://www.federalregister.gov/d/2026-19555", "date": "2026-09-23",
        "checked_by": "Reviewer", "checked_on": "2026-11-03",
    }])
    fake["judge"] = _judge(("C1", [_evidence("C1-S1", "supports", "Enhancing Program Integrity and Interagency Coordination")]))

    claim = _check("H-1B petitions get a new program integrity review").claims[0]

    assert claim.verdict == rumors.ANNOUNCED


def test_withdrawn_proposal_says_withdrawn(fake):
    fake["law"], fake["pending"] = [], []
    fake["split"] = _claims(("asylum work permits will change", "Asylum applicants' work permits will change.", True))
    fake["rules"] = rule_tracker.group_federal_register([
        _raw("90 FR 1", "Employment Authorization Reform for Asylum Applicants", kind="Proposed Rule", rin="1615-AC99",
             action="Proposed rule.", published="2025-01-01"),
        _raw("90 FR 2", "Withdrawal of Notices of Proposed Rulemaking", kind="Proposed Rule", rin="1615-AC99",
             action="Notice of withdrawal of proposed rules.", published="2025-06-01"),
    ])
    fake["judge"] = _judge(("C1", [_evidence("C1-S1", "supports", "Employment Authorization Reform for Asylum Applicants")]))

    claim = _check("asylum work permits will change: employment authorization reform for asylum applicants").claims[0]

    assert (claim.verdict, claim.reason) == (rumors.FALSE_OR_UNVERIFIABLE, rumors.WITHDRAWN)


def test_a_supporting_block_outranks_supporting_law_in_effect():
    claim = rumors.Claim("x", "x", True, evidence=[
        rumors.Evidence("a", "", "", "supports", "", rule_tracker.IN_EFFECT, "", None),
        rumors.Evidence("b", "", "", "supports", "", rule_tracker.BLOCKED, "", None),
    ])

    rumors._decide(claim)

    assert claim.verdict == rumors.BLOCKED


def test_official_links_and_citations_are_recognized_and_other_links_listed():
    text = (
        "See https://www.federalregister.gov/documents/2026/07/17/2026-15190/fixed-time and "
        "https://www.ecfr.gov/current/title-8/section-214.2 and 91 FR 44976, 8 CFR 214.1. "
        "Source: https://news.example.com/2026/11/h1b-fee-100000"
    )

    references, others = rumors.official_references(text)

    assert {"2026-15190", "8 CFR 214.2", "91 FR 44976", "8 CFR 214.1"} <= references
    assert others == ["https://news.example.com/2026/11/h1b-fee-100000"]


def test_a_named_federal_register_document_is_offered_as_evidence(fake):
    fake["law"], fake["pending"] = [], []
    fake["split"] = _claims(("This rule is final", "The fixed admission rule is final.", True))
    fake["rules"] = rule_tracker.group_federal_register([_raw("91 FR 44976", "Establishing a Fixed Time Period of Admission", "2026-09-15")])
    fake["judge"] = _judge()

    _check("This rule is final https://www.federalregister.gov/documents/2026/07/17/2026-15190/x")

    assert "91 FR 44976" in fake["prompts"][1]


def test_link_words_reach_the_splitter_but_links_arent_opened(fake, monkeypatch):
    import httpx

    def no_network(*args, **kwargs):
        raise AssertionError("a link was fetched")

    monkeypatch.setattr(httpx, "get", no_network)
    monkeypatch.setattr(httpx.Client, "send", no_network)
    fake["split"] = _claims()

    result = _check("Look https://news.example.com/2026/11/h1b-fee-100000")

    assert "h1b fee 100000" in fake["prompts"][0]
    assert result.other_links == ["https://news.example.com/2026/11/h1b-fee-100000"]


def test_says_when_a_claim_names_the_persons_status(fake):
    fake["split"] = _claims(ONE_CLAIM)
    fake["judge"] = _judge(("C1", [_evidence("C1-S1", "supports", LAW_QUOTE)]))

    result = _check(rows=[("status_or_class", "F-1", "I-20")])

    assert result.your_statuses == ["F-1"]
    assert result.claims[0].names_your_status == ["F-1"]


def test_model_unavailable_is_reported_not_guessed(fake):
    fake["split"] = ai.AIUnavailable()

    result = _check()

    assert result.unavailable and result.claims == []


def test_more_claims_than_checked_is_said(fake):
    fake["split"] = _claims(ONE_CLAIM, more=True)
    fake["judge"] = _judge()

    assert _check().too_many_claims


def test_long_text_is_cut_to_the_limit(fake):
    fake["split"] = _claims()

    _check("a" * (rumors.MAX_TEXT_CHARACTERS + 500))

    assert "a" * rumors.MAX_TEXT_CHARACTERS in fake["prompts"][0]
    assert "a" * (rumors.MAX_TEXT_CHARACTERS + 1) not in fake["prompts"][0]


def test_referral_for_risky_topics(fake):
    fake["split"] = _claims()

    assert _check("ICE agents will detain anyone out of status").referral == "attorney"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(auth, "get_user", lambda token: auth.User("user-1", "person@example.com"))
    monkeypatch.setattr(profile, "saved_rows", lambda user_id: [])
    client = TestClient(app, follow_redirects=False)
    client.cookies.set(ACCESS_COOKIE, "good-access")
    return client


def test_rumor_page_needs_an_account():
    assert TestClient(app, follow_redirects=False).get("/rumors").headers["location"] == "/login"


def test_rumor_page_shows_each_verdict_with_its_source_and_date(client, fake):
    fake["split"] = _claims(ONE_CLAIM, ("OPT will cost money soon", "There will be a fee for OPT.", True))
    fake["judge"] = _judge(
        ("C1", [_evidence("C1-S1", "supports", LAW_QUOTE)]),
        ("C2", []),
    )
    fake["rules"] = [rule_tracker.TrackedRule("x", "x", updated_at=datetime(2026, 11, 3, tzinfo=UTC))]

    page = client.post("/rumors", data={"text": FORWARD}).text

    assert "Confirmed and in effect" in page
    assert "False or unverifiable" in page and "Treat this as a rumor." in page
    assert "8 CFR 214.2" in page and "Source as of 2026-10-14" in page
    assert "Rule stages as of 2026-11-03" in page


def test_empty_text_is_rejected(client):
    assert client.post("/rumors", data={"text": "  "}).status_code == 400


@pytest.mark.parametrize(("quote", "found"), [
    ("has 30 days to depart the United States", True),
    ("An F-1 student ... has 30 days to depart", True),
    ("An F-1 student… 30 days to depart the United States", True),
    ("has 30 days ... An F-1 student", False),
    ("An F-1 ... 30 days", False),
    ("has 60 days to depart the United States", False),
    ("days to depart the Unit", False),
])
def test_quotes_joined_with_ellipses_must_match_part_by_part_in_order(quote, found):
    assert rumors.quote_found(quote, LAW.body) is found


def test_non_breaking_hyphens_in_claims_are_made_plain(fake):
    fake["split"] = _claims(("graduates get 60 days", "F‑1 students get 60 days.", True))
    fake["judge"] = _judge()

    assert _check("F-1 graduates get 60 days").claims[0].text == "F-1 students get 60 days."


def test_pending_rule_is_shown_with_its_official_summary_which_can_be_quoted(fake):
    fake["law"] = []
    fake["pending"] = [search.Passage(
        "91 FR 57807", "Eliminating the Discretionary 60-Day Grace Period", "https://www.federalregister.gov/d/2026-2",
        "proposed", date(2026, 9, 11), "Entities that hire E-1, H-1B or L-1 nonimmigrants filed petitions.", 0.5,
    )]
    raw = _raw("91 FR 57807", "Eliminating the Discretionary 60-Day Grace Period", kind="Proposed Rule",
               rin="1615-AD30", action="Notice of proposed rulemaking.", published="2026-09-11")
    raw["abstract"] = "DHS proposes to eliminate the discretionary grace period of up to 60 days for H-1B and other workers."
    fake["rules"] = rule_tracker.group_federal_register([raw])
    fake["split"] = _claims(("60 days grace period khatam", "A proposal would end the 60-day grace period for H-1B workers.", True))
    fake["judge"] = _judge(("C1", [_evidence("C1-S1", "supports", "proposes to eliminate the discretionary grace period of up to 60 days")]))

    claim = _check("H-1B: 60 days grace period khatam karne ka proposal").claims[0]

    assert "DHS proposes to eliminate" in fake["prompts"][1]
    assert claim.verdict == rumors.PROPOSED


def test_law_in_effect_cant_make_a_claim_about_a_change_false(fake):
    fake["split"] = _claims(("DHS wants a 60 day limit", "DHS wants F-1 students to get 60 days to leave.", True), kind="change")
    fake["judge"] = _judge(("C1", [_evidence("C1-S1", "contradicts", LAW_QUOTE)]))

    claim = _check("DHS wants a 60 day limit for F-1").claims[0]

    assert (claim.verdict, claim.reason) == (rumors.FALSE_OR_UNVERIFIABLE, rumors.UNVERIFIABLE)
    assert "(about a change)" in fake["prompts"][1]


def test_official_search_words_are_used_to_find_sources_but_not_as_evidence(fake, monkeypatch):
    queries = []
    monkeypatch.setattr(search, "search", lambda user_id, q, limit=8, statuses=search.IN_EFFECT: queries.append(q) or [])
    fake["split"] = _claims(ONE_CLAIM, search_words="alien registration receipt card")
    fake["judge"] = _judge()

    _check()

    assert all("alien registration receipt card" in q for q in queries)
    assert "alien registration receipt card" not in fake["prompts"][1]


def test_an_empty_split_of_a_real_message_is_tried_once_more(fake, monkeypatch):
    replies = [_claims(), _claims(ONE_CLAIM)]
    monkeypatch.setattr(ai, "text_json", lambda prompt, max_tokens=3000: (
        fake["prompts"].append(prompt) or (replies.pop(0) if prompt.startswith("You split") else _judge())
    ))

    assert len(_check().claims) == 1


def test_a_short_message_without_claims_isnt_retried(fake):
    fake["split"] = _claims()

    _check("hello there")

    assert len(fake["prompts"]) == 1


def test_support_must_show_the_claims_own_numbers(fake):
    fake["split"] = _claims(("graduates get 60 days", "F-1 students have 60 days to depart the United States.", True))
    fake["judge"] = _judge(("C1", [_evidence("C1-S1", "supports", LAW_QUOTE)]))

    claim = _check("F-1 graduates get 60 days").claims[0]

    assert claim.evidence == []
    assert claim.verdict != rumors.CONFIRMED


def test_a_number_inside_another_number_doesnt_count(fake):
    fake["split"] = _claims(("graduates get 3 days", "F-1 students have 3 days to depart the United States.", True))
    fake["judge"] = _judge(("C1", [_evidence("C1-S1", "supports", LAW_QUOTE)]))

    assert _check("F-1 graduates get 3 days").claims[0].evidence == []


def test_status_names_arent_treated_as_numbers_to_find(fake):
    fake["split"] = _claims(ONE_CLAIM)
    fake["judge"] = _judge(("C1", [_evidence("C1-S1", "supports", "has 30 days to depart the United States")]))

    assert _check().claims[0].verdict == rumors.CONFIRMED


def _judge_with_today(claim, evidence, rule_today):
    return {"results": [{"claim": claim, "evidence": evidence, "rule_today": rule_today}]}


def test_a_proposal_also_says_what_the_rule_is_today(fake):
    fake["split"] = _claims(("OPT will cost money soon", "There will be a fee for OPT.", True), kind="change")
    fake["judge"] = _judge_with_today(
        "C1", [_evidence("C1-S2", "supports", PENDING_QUOTE)], {"source": "C1-S1", "quote": LAW_QUOTE},
    )

    claim, = _check("OPT will cost money soon").claims

    assert claim.verdict == rumors.PROPOSED
    assert claim.rule_today.citation == "8 CFR 214.2" and claim.rule_today.quote == LAW_QUOTE


def test_the_rule_today_never_comes_from_a_proposal(fake):
    fake["split"] = _claims(("OPT will cost money soon", "There will be a fee for OPT.", True), kind="change")
    fake["judge"] = _judge_with_today(
        "C1", [_evidence("C1-S2", "supports", PENDING_QUOTE)], {"source": "C1-S2", "quote": PENDING_QUOTE},
    )

    claim, = _check("OPT will cost money soon").claims

    assert claim.rule_today is None


def test_the_rule_today_needs_a_real_quote(fake):
    fake["split"] = _claims(ONE_CLAIM)
    fake["judge"] = _judge_with_today("C1", [], {"source": "C1-S1", "quote": "students get 60 days to depart the United States"})

    claim, = _check().claims

    assert claim.verdict == rumors.FALSE_OR_UNVERIFIABLE and claim.rule_today is None


def test_the_rule_today_must_be_about_the_claims_status(fake):
    fake["law"] = [search.Passage("22 CFR 62.1", "Exchange visitors", "https://x", "in_effect", date(2026, 10, 14),
                                  "A J-1 exchange visitor has 30 days to depart the United States after the program.", 1.0)]
    fake["split"] = _claims(ONE_CLAIM)
    fake["judge"] = _judge_with_today("C1", [], {"source": "C1-S1", "quote": "has 30 days to depart the United States"})

    claim, = _check().claims

    assert claim.rule_today is None


def test_supporting_law_in_effect_is_the_rule_today_when_none_is_named(fake):
    fake["split"] = _claims(ONE_CLAIM)
    fake["judge"] = _judge(("C1", [_evidence("C1-S1", "supports", LAW_QUOTE)]))

    claim, = _check().claims

    assert claim.verdict == rumors.CONFIRMED and claim.rule_today.quote == LAW_QUOTE


def test_page_ends_each_claim_with_the_rule_today_or_says_it_wasnt_found(client, fake):
    fake["split"] = _claims(ONE_CLAIM, ("OPT will cost money soon", "There will be a fee for OPT.", True))
    fake["judge"] = {"results": [
        {"claim": "C1", "evidence": [], "rule_today": {"source": "C1-S1", "quote": LAW_QUOTE}},
        {"claim": "C2", "evidence": [], "rule_today": None},
    ]}

    page = re.sub(r"\s+", " ", client.post("/rumors", data={"text": FORWARD}).text)

    assert page.count("The rule today") == 2
    assert f'"{LAW_QUOTE}"' in page
    assert "We couldn&#39;t find the law that covers this" in page or "We couldn't find the law that covers this" in page


@pytest.mark.parametrize("claim_text", [
    "F-1 students now get 30 days to leave after graduation, not 60 days.",
    "F-1 students get 30 days instead of 60 to leave after graduation.",
    "F-1 students now get 30 days to depart, down from 60.",
])
def test_a_number_the_claim_rules_out_neednt_be_quoted(fake, claim_text):
    fake["split"] = _claims((ONE_CLAIM[0], claim_text, True))
    fake["judge"] = _judge(("C1", [_evidence("C1-S1", "supports", LAW_QUOTE)]))

    claim, = _check().claims

    assert claim.verdict == rumors.CONFIRMED


def test_every_asserted_number_must_still_be_quoted(fake):
    fake["split"] = _claims((ONE_CLAIM[0], "F-1 students get 30 days and a 60 day extension to leave.", True))
    fake["judge"] = _judge(("C1", [_evidence("C1-S1", "supports", LAW_QUOTE)]))

    claim, = _check().claims

    assert claim.verdict == rumors.FALSE_OR_UNVERIFIABLE
