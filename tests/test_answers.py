from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import ai, answers, auth, profile, rule_tracker, search
from app.main import ACCESS_COOKIE, app

LAW = search.Passage(
    "8 CFR 214.2", "Special requirements", "https://www.ecfr.gov/current/title-8/section-214.2", "in_effect",
    date(2026, 10, 14), "An F-1 student may not accrue an aggregate of more than 90 days of unemployment during any post-completion OPT.", 1.0,
)
PROPOSED = search.Passage(
    "91 FR 64566", "Optional Practical Training Fees", "https://www.federalregister.gov/d/x", "proposed",
    date(2026, 10, 8), "DHS proposes to establish a new fee for students who apply for practical training.", 0.5,
)
QUOTE = "may not accrue an aggregate of more than 90 days of unemployment"


@pytest.fixture
def fake(monkeypatch):
    state = {"draft": {}, "prompts": []}

    def fake_search(user_id, question, limit=8, statuses=search.IN_EFFECT):
        return [PROPOSED] if statuses == search.PENDING else [LAW]

    def fake_text_json(prompt, max_tokens=3000):
        state["prompts"].append(prompt)
        if isinstance(state["draft"], Exception):
            raise state["draft"]
        return state["draft"]

    monkeypatch.setattr(search, "search", fake_search)
    monkeypatch.setattr(ai, "text_json", fake_text_json)
    monkeypatch.setattr(rule_tracker, "load", lambda user_id: state["rules"])
    state["rules"] = []
    return state


def _ask(question="How many unemployment days on OPT?", rows=()):
    return answers.answer("user-1", question, list(rows), [])


def _sentence(text="You can have up to 90 days of unemployment on OPT.", source="S1", quote=QUOTE):
    return {"text": text, "source": source, "quote": quote}


def test_supported_sentence_is_kept_with_its_citation(fake):
    fake["draft"] = {"about": "own", "sentences": [_sentence()]}

    result = _ask()

    assert [s.text for s in result.statements] == ["You can have up to 90 days of unemployment on OPT."]
    assert result.citations[0].citation == "8 CFR 214.2"
    assert result.citations[0].legal_status == "in_effect"
    assert not result.not_found


@pytest.mark.parametrize(
    "sentence",
    [
        _sentence(quote="students may work unlimited days without any limits"),
        _sentence(source="S9"),
        _sentence(source="P1"),
        _sentence(quote="more than 90"),
        _sentence(text="You can have up to 150 days of unemployment on OPT."),
        _sentence(text="Your deadline is 2027-03-01."),
        {"text": "No source given."},
        "not even an object",
    ],
    ids=["quote-not-in-passage", "unknown-source", "pending-used-as-law", "quote-too-short",
         "made-up-number", "made-up-date", "missing-fields", "wrong-shape"],
)
def test_unsupported_sentences_are_dropped_and_the_answer_is_not_found(fake, sentence):
    fake["draft"] = {"about": "own", "sentences": [sentence]}

    result = _ask()

    assert result.statements == []
    assert result.citations == []
    assert result.not_found


def test_two_passages_from_one_section_share_one_source(fake, monkeypatch):
    second = search.Passage(LAW.citation, LAW.title, LAW.url, LAW.legal_status, LAW.source_as_of,
                            "Students must report changes of employer within 10 days to the school official.", 0.9)
    monkeypatch.setattr(search, "search", lambda user_id, q, limit=8, statuses=search.IN_EFFECT: [] if statuses == search.PENDING else [LAW, second])
    fake["draft"] = {"about": "own", "sentences": [
        _sentence(),
        {"text": "Employer changes must be reported within 10 days.", "source": "S2", "quote": "report changes of employer within 10 days"},
    ]}

    result = _ask()

    assert [s.citation for s in result.statements] == [1, 1]
    assert len(result.citations) == 1


def test_rule_for_one_status_can_t_be_stated_for_another(fake, monkeypatch):
    j1_rule = search.Passage("22 CFR 62.23", "College and university students", "https://x.gov", "in_effect",
                             date(2026, 10, 21), "Students may work on campus for up to 20 hours a week while school is in session.", 1.0)
    monkeypatch.setattr(search, "search", lambda user_id, q, limit=8, statuses=search.IN_EFFECT: [] if statuses == search.PENDING else [j1_rule])
    quote = "may work on campus for up to 20 hours a week"
    fake["draft"] = {"about": "general", "sentences": [
        {"text": "F-1 students may work on campus up to 20 hours a week.", "source": "S1", "quote": quote},
        {"text": "Students may work on campus up to 20 hours a week.", "source": "S1", "quote": quote},
    ]}

    result = _ask()

    assert [s.text for s in result.statements] == ["Students may work on campus up to 20 hours a week."]


def test_quote_matching_ignores_case_and_punctuation(fake):
    fake["draft"] = {"about": "own", "sentences": [_sentence(quote="MAY NOT accrue, an aggregate of more than 90 days")]}

    assert len(_ask().statements) == 1


def test_status_and_form_names_aren_t_mistaken_for_made_up_numbers(fake):
    text = "F-1 students on OPT can have up to 90 days of unemployment, and the I-20 matters."
    fake["draft"] = {"about": "own", "sentences": [_sentence(text=text)]}

    assert len(_ask().statements) == 1


def test_unusual_hyphens_are_made_plain(fake):
    text = "F‑1 students on OPT can have up to 90 days of unemployment."
    fake["draft"] = {"about": "own", "sentences": [_sentence(text=text)]}

    assert [s.text for s in _ask().statements] == ["F-1 students on OPT can have up to 90 days of unemployment."]


def test_numbers_from_the_confirmed_profile_are_allowed(fake):
    rows = [("i20_opt_end", "2028-05-31", "I-20")]
    text = "Your OPT ends on 2028-05-31, and up to 90 days of unemployment are allowed."
    fake["draft"] = {"about": "own", "sentences": [_sentence(text=text)], "profile_fields_used": ["i20_opt_end", "made_up"]}

    result = _ask(rows=rows)

    assert len(result.statements) == 1
    assert result.profile_used == ["I-20 opt end"]


def test_pending_rules_stay_separate_and_can_t_cite_law(fake):
    fake["draft"] = {
        "about": "general",
        "sentences": [],
        "pending": [
            {"text": "A new fee for OPT has been proposed.", "source": "P1", "quote": "DHS proposes to establish a new fee"},
            {"text": "Law used as pending.", "source": "S1", "quote": QUOTE},
        ],
    }

    result = _ask()

    assert [s.text for s in result.pending] == ["A new fee for OPT has been proposed."]
    assert result.citations[0].legal_status == "proposed"
    assert result.not_found


def test_us_citizen_asking_about_themselves_is_declined(fake):
    fake["draft"] = {"about": "us_citizen_self", "sentences": [_sentence()]}

    result = _ask("I'm a US citizen, do I need a visa to live here?")

    assert result.declined_citizen
    assert result.statements == []


def test_answer_about_someone_else_is_marked(fake):
    fake["draft"] = {"about": "someone_else", "sentences": [_sentence()]}

    assert _ask("Can my H-4 wife work?").about_someone_else


@pytest.mark.parametrize(
    "question",
    ["I got an RFE, what now?", "My application was denied", "I received a notice to appear",
     "ICE officers came to my house", "I think I'm out of status", "I overstayed my visa"],
)
def test_risky_topics_always_get_a_referral(fake, question):
    fake["draft"] = {"about": "own", "sentences": []}

    assert _ask(question).referral == "attorney"


def test_students_are_also_pointed_to_their_dso(fake):
    fake["draft"] = {"about": "own", "sentences": []}

    result = _ask("Was my OPT application denied?", rows=[("i20_school", "Sample State University", "I-20")])

    assert result.referral == "dso_and_attorney"


def test_ordinary_questions_get_no_referral(fake):
    fake["draft"] = {"about": "own", "sentences": [_sentence()]}

    assert _ask().referral is None


def test_provider_failure_is_reported_not_treated_as_not_found(fake):
    fake["draft"] = ai.AIUnavailable()

    result = _ask()

    assert result.unavailable
    assert not result.not_found


def test_prompt_carries_only_the_found_passages_and_separates_pending(fake):
    fake["draft"] = {"about": "own", "sentences": []}

    _ask(rows=[("passport_expiry", "2031-02-03", "Passport")])

    prompt = fake["prompts"][0]
    assert "[S1] 8 CFR 214.2" in prompt
    assert "[P1] 91 FR 64566" in prompt
    assert "Pending rules (NOT law yet" in prompt
    assert "passport_expiry" in prompt


@pytest.fixture
def client(monkeypatch, fake):
    monkeypatch.setattr(auth, "get_user", lambda token: auth.User("user-1", "person@example.com"))
    monkeypatch.setattr(profile, "saved_rows", lambda user_id: [])
    monkeypatch.setattr(profile, "job_periods", lambda user_id: [])
    client = TestClient(app, follow_redirects=False)
    client.cookies.set(ACCESS_COOKIE, "good-access")
    return client


def test_ask_page_requires_login():
    assert TestClient(app, follow_redirects=False).get("/ask").headers["location"] == "/login"


def test_ask_page_shows_answer_sources_and_labels(client, fake):
    fake["draft"] = {"about": "own", "sentences": [_sentence()],
                     "pending": [{"text": "A new fee was proposed.", "source": "P1", "quote": "DHS proposes to establish a new fee"}]}

    page = client.post("/ask", data={"question": "How many unemployment days on OPT?"}).text

    assert "up to 90 days" in page
    assert 'href="https://www.ecfr.gov/current/title-8/section-214.2"' in page
    assert "In effect" in page
    assert "Pending rules (not law yet)" in page
    assert "Proposed, not law" in page
    assert "not legal advice" in page


def test_ask_page_says_not_found_instead_of_guessing(client, fake):
    fake["draft"] = {"about": "own", "sentences": [_sentence(quote="something the passage never says at all")]}

    page = client.post("/ask", data={"question": "Something obscure?"}).text

    assert "Not found." in page
    assert "Sources" not in page


def test_follow_up_carries_recent_questions_in_the_page_only(client, fake):
    fake["draft"] = {"about": "own", "sentences": []}

    page = client.post("/ask", data={"question": "Third?", "history": ["First?", "Second?"]}).text

    assert 'name="history" value="Second?"' in page
    assert 'name="history" value="Third?"' in page
    assert 'value="First?"' not in page


def _fixed_admission_rule(checked_by="Reviewer"):
    rules = rule_tracker.group_federal_register([{
        "citation": "91 FR 44976", "type": "Rule", "publication_date": "2026-07-17", "effective_on": "2026-09-15",
        "regulation_id_numbers": ["1653-AA95"], "action": "Final rule.", "title": "Establishing a Fixed Time Period of Admission",
        "document_number": "2026-1", "html_url": "https://www.federalregister.gov/d/2026-1", "abstract": "",
    }])
    return rule_tracker.apply_reviewed(rules, [{
        "rule": "1653-AA95", "kind": "court_order", "citation": "No. 1:26-cv-13799", "title": "Presidents' Alliance v. DHS",
        "url": "https://www.govinfo.gov/app/details/x", "date": "2026-09-14", "court": "D. Mass.",
        "scope": "Nationwide.", "affects": ["8 CFR 214.2"], "checked_by": checked_by, "checked_on": "2026-11-03",
    }])


def test_cited_section_under_a_court_order_carries_the_trackers_note(fake):
    fake["draft"] = {"about": "own", "sentences": [_sentence()]}
    fake["rules"] = _fixed_admission_rule()

    result = answers.answer("user-1", "How many unemployment days on OPT?", [], [], date(2026, 11, 3))

    assert result.tracker_warning
    [note] = result.citations[0].tracker_notes
    assert "Blocked by a court" in note and "Nationwide." in note


def test_no_note_when_the_order_isnt_checked_or_the_section_isnt_named(fake):
    fake["draft"] = {"about": "own", "sentences": [_sentence()]}
    fake["rules"] = _fixed_admission_rule(checked_by="")

    assert not answers.answer("user-1", "Q?", [], [], date(2026, 11, 3)).tracker_warning


def test_pending_source_shows_the_trackers_stage_when_it_has_moved_on(fake):
    fake["draft"] = {"about": "general", "sentences": [], "pending": [{
        "text": "DHS proposes a new fee for practical training.", "source": "P1",
        "quote": "DHS proposes to establish a new fee",
    }]}
    fake["rules"] = rule_tracker.group_federal_register([{
        "citation": "91 FR 64566", "type": "Rule", "publication_date": "2026-10-08", "effective_on": "2026-11-01",
        "regulation_id_numbers": ["1653-ZZ01"], "action": "Final rule.", "title": "Optional Practical Training Fees",
        "document_number": "2026-2", "html_url": "https://www.federalregister.gov/d/2026-2", "abstract": "",
    }])

    result = answers.answer("user-1", "OPT fee?", [], [], date(2026, 11, 3))

    assert result.citations[0].tracker_notes == ["In effect since November 1, 2026."]



def test_exchange_visitor_rules_count_as_naming_j1_but_not_f1():
    assert answers.names_every_status("J-1 visitors can be reinstated.", "22 CFR 62.45 An exchange visitor may apply")
    assert not answers.names_every_status("F-1 students can be reinstated.", "22 CFR 62.45 An exchange visitor may apply")
    assert answers.names_every_status("Students can be reinstated.", "anything")
