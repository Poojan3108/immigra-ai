import re
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import alerts, auth, deadlines, profile, rule_tracker
from app.main import ACCESS_COOKIE, app

TODAY = date(2026, 11, 3)
USER = auth.User("user-1", "person@example.com")


def _by_label(tracker):
    return {item.label: item for item in tracker.deadlines}


def _unavailable(tracker):
    return {item.label: item for item in tracker.unavailable}


F1_STUDENT = [
    ("status_or_class", "F-1", "I-20"),
    ("i20_program_end", "2027-05-15", "I-20"),
    ("i20_travel_signature_date", "2026-08-31", "I-20"),
    ("passport_expiry", "2030-01-01", "Passport"),
]
F1_ON_OPT = [
    ("status_or_class", "F-1", "I-20"),
    ("i20_program_end", "2026-05-15", "I-20"),
    ("i20_opt_type", "Post-completion", "I-20"),
    ("i20_opt_start", "2026-06-01", "I-20"),
    ("i20_opt_end", "2027-05-31", "I-20"),
    ("i20_travel_signature_date", "2026-08-31", "I-20"),
    ("ead_category", "C3B", "EAD"),
    ("ead_valid_from", "2026-06-01", "EAD"),
    ("ead_expiry", "2027-05-31", "EAD"),
]


def test_every_rule_has_a_source_and_a_known_kind():
    for rule in deadlines.rules():
        assert rule["kind"] in {"offset", "needs_input", "not_calculated", "unemployment", "cap_gap", "job_loss"}
        assert rule["source"]["citation"].startswith(("8 CFR", "22 CFR", "8 U.S.C."))
        assert rule["source"]["url"].startswith("https://www.ecfr.gov/")
        if rule["kind"] == "offset":
            assert ("days" in rule) != ("months" in rule)


def test_printed_dates_match_the_profile_exactly_for_any_status():
    rows = [("status_or_class", "U-1", "I-797"), ("i797_valid_until", "2028-02-29", "I-797")]

    tracker = deadlines.track(rows, TODAY)

    item = _by_label(tracker)["Your I-797 approval ends"]
    assert item.due == date(2028, 2, 29)
    assert item.source.citation == "Your I-797"
    assert tracker.statuses_without_rules == ["U-1"]


def test_f1_student_gets_30_days_after_program_end_from_the_current_regulation():
    tracker = deadlines.track(F1_STUDENT, TODAY)

    item = _by_label(tracker)["End of the 30 days after your program end date"]
    assert item.due == date(2027, 6, 14)
    assert item.source.citation == "8 CFR 214.2(f)(5)(v)"
    assert item.source.effective_on == "2026-09-15"
    assert "May 15, 2027, plus 30 days" in item.based_on
    assert "End of the 30 days after your OPT ends" not in _by_label(tracker)


def test_travel_signature_on_opt_lasts_six_months_and_off_opt_is_not_guessed():
    on_opt = deadlines.track(F1_ON_OPT, TODAY)
    student = deadlines.track(F1_STUDENT, TODAY)

    signature = _by_label(on_opt)["Travel signature on your I-20 stops counting for re-entry on OPT"]
    assert signature.due == date(2027, 2, 28)
    assert signature.source.citation == "8 CFR 214.2(f)(13)(ii)"
    assert "How long your travel signature lasts" in _unavailable(student)
    assert not any("Travel signature" in label for label in _by_label(student))


def test_opt_grace_period_counts_from_the_ead_and_opt_inputs_are_listed():
    tracker = deadlines.track(F1_ON_OPT, TODAY)

    assert _by_label(tracker)["End of the 30 days after your OPT ends"].due == date(2027, 6, 30)
    assert "End of the 30 days after your program end date" not in _by_label(tracker)
    missing = _unavailable(tracker)
    assert "Unemployment days on OPT" in missing
    assert "End of your cap-gap extension" in missing


def test_a_non_opt_ead_is_not_used_for_opt_dates():
    rows = [*F1_ON_OPT]
    rows[6] = ("ead_category", "C9", "EAD")

    tracker = deadlines.track(rows, TODAY)

    item = _by_label(tracker)["End of the 30 days after your OPT ends"]
    assert item.based_on.startswith("I-20 opt end")
    assert not any("EAD" in mismatch.first for mismatch in tracker.mismatches)


def test_duration_of_status_is_not_given_a_date():
    rows = [("status_or_class", "F-1", "I-94"), ("i94_admit_until", "D/S", "I-94")]

    tracker = deadlines.track(rows, TODAY)

    assert not any("I-94" in label for label in _by_label(tracker))
    item = _unavailable(tracker)["Your I-94 end date"]
    assert "D/S" in item.reason
    assert item.source.citation == "91 FR 44976"


def test_missing_data_is_named_not_estimated():
    tracker = deadlines.track([("status_or_class", "F-1", "I-20")], TODAY)

    assert tracker.deadlines == []
    reason = _unavailable(tracker)["End of the 30 days after your program end date"].reason
    assert "I-20 program end" in reason


def test_h1b_job_loss_rule_needs_the_last_day_of_work():
    rows = [("status_or_class", "H1B", "I-797"), ("i797_valid_until", "2028-09-30", "I-797")]

    tracker = deadlines.track(rows, TODAY)

    assert tracker.statuses == ["H-1B"]
    assert tracker.statuses_without_rules == []
    assert _unavailable(tracker)["End of the 60 days after your job ended"].source.citation == "8 CFR 214.1(l)(2)"


def test_deadlines_are_sorted_and_levelled():
    rows = [
        ("passport_expiry", "2026-11-20", "Passport"),
        ("visa_expiry", "2026-10-01", "Visa"),
        ("ead_expiry", "2027-01-15", "EAD"),
        ("green_card_expiry", "2030-01-01", "Green card"),
    ]

    tracker = deadlines.track(rows, TODAY)

    assert [item.due for item in tracker.deadlines] == sorted(item.due for item in tracker.deadlines)
    assert [item.level for item in tracker.deadlines] == ["passed", "soon", "upcoming", "later"]


def test_mismatches_name_both_fields_and_values():
    rows = [
        ("i94_admit_until", "2027-01-10", "I-94"),
        ("i797_valid_until", "2028-09-30", "I-797"),
        ("passport_expiry", "2027-01-10", "Passport"),
        ("status_or_class", "F-1", "I-20"),
        ("status_or_class", "H-1B", "I-797"),
    ]

    mismatches = deadlines.track(rows, TODAY).mismatches

    i94 = next(m for m in mismatches if m.first == "I-94 admit until")
    assert (i94.first_value, i94.second, i94.second_value) == ("January 10, 2027", "I-797 valid until", "September 30, 2028")
    assert i94.why
    assert any(m.first == "Passport expiry" and m.second == "I-797 valid until" for m in mismatches)
    status = next(m for m in mismatches if m.first_value in {"F-1", "H-1B"})
    assert {status.first_value, status.second_value} == {"F-1", "H-1B"}


def test_ead_and_i20_opt_dates_that_differ_are_flagged():
    rows = [*F1_ON_OPT]
    rows[8] = ("ead_expiry", "2027-05-20", "EAD")

    mismatches = deadlines.track(rows, TODAY).mismatches

    assert [(m.first, m.second) for m in mismatches] == [("EAD expiry", "I-20 opt end")]


def test_q_and_a_gets_only_law_based_dates_from_the_tracker():
    tracker = deadlines.track(F1_ON_OPT, TODAY)

    rows = deadlines.as_profile_rows(tracker)

    assert ("tracker: End of the 30 days after your OPT ends", "2027-06-30", "Deadline tracker") in rows
    assert not any("EAD expires" in key for key, _, _ in rows)  # printed dates are already in the profile


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(auth, "get_user", lambda token: USER)
    monkeypatch.setattr(profile, "job_periods", lambda user_id: [])
    monkeypatch.setattr(profile, "reminders_enabled", lambda user_id: False)
    monkeypatch.setattr(rule_tracker, "load", lambda user_id: [])
    monkeypatch.setattr(alerts, "approved_changes", lambda user_id: [])
    client = TestClient(app, follow_redirects=False)
    client.cookies.set(ACCESS_COOKIE, "good-access")
    return client


def test_tracker_page_shows_dates_with_sources(client, monkeypatch):
    monkeypatch.setattr(profile, "saved_rows", lambda user_id: F1_ON_OPT)
    client.cookies.set("tz", "America/Chicago")

    response = client.get("/tracker")

    assert response.status_code == 200
    text = re.sub(r"\s+", " ", response.text)
    assert "June 30, 2027" in text
    assert "8 CFR 214.2(f)(5)(v)" in text
    assert "What we can't work out" in text
    assert text.index("February 28, 2027") < text.index("May 31, 2027") < text.index("June 30, 2027")


def test_tracker_page_with_no_profile(client, monkeypatch):
    monkeypatch.setattr(profile, "saved_rows", lambda user_id: [])

    response = client.get("/tracker")

    assert "nothing to track" in response.text


def test_tracker_page_says_when_a_status_has_no_rules(client, monkeypatch):
    monkeypatch.setattr(profile, "saved_rows", lambda user_id: [("status_or_class", "TPS", "EAD"), ("status_or_class", "J-1", "DS-2019")])

    response = client.get("/tracker")

    assert "We don't have rule-based deadlines for TPS, J-1 yet" in response.text
    assert "may have other deadlines" in response.text


def test_tracker_requires_login():
    response = TestClient(app, follow_redirects=False).get("/tracker")

    assert response.status_code == 303


# Unemployment on OPT (T1.4). F1_ON_OPT's EAD runs June 1, 2026 to May 31, 2027, so by Nov 3 that's 156 OPT days.
def _count(tracker):
    return {item.label: item for item in tracker.counts}["Unemployment days on OPT"]


def test_unemployment_days_are_counted_exactly_with_the_inputs_shown():
    tracker = deadlines.track(F1_ON_OPT, TODAY, jobs=[(date(2026, 7, 1), date(2026, 9, 30))])

    count = _count(tracker)
    assert (count.used, count.limit, count.remaining) == (64, 90, 26)  # 156 days, 92 of them worked
    assert count.inputs[0] == "Counting from EAD valid from, June 1, 2026"
    assert "Job from July 1, 2026 to September 30, 2026" in count.inputs
    assert count.source.citation == "8 CFR 214.2(f)(10)(ii)(E)"
    limit_day = next(item for item in tracker.deadlines if "unemployment limit" in item.label)
    assert limit_day.due == date(2026, 11, 29)


def test_a_current_job_stops_the_count_and_gives_no_limit_date():
    tracker = deadlines.track(F1_ON_OPT, TODAY, jobs=[(date(2026, 6, 20), None)])

    assert _count(tracker).used == 19
    assert not any("unemployment limit" in item.label for item in tracker.deadlines)


def test_overlapping_jobs_count_each_day_once():
    jobs = [(date(2026, 6, 1), date(2026, 8, 31)), (date(2026, 8, 1), date(2026, 11, 3))]

    assert _count(deadlines.track(F1_ON_OPT, TODAY, jobs=jobs)).used == 0


def test_no_jobs_is_counted_only_when_the_person_says_so():
    assert "Unemployment days on OPT" in _unavailable(deadlines.track(F1_ON_OPT, TODAY))

    tracker = deadlines.track([*F1_ON_OPT, ("entered_no_jobs", "yes", "Entered by you")], TODAY)

    count = _count(tracker)
    assert (count.used, count.remaining) == (156, -66)
    assert count.inputs[-1] == "No jobs entered"
    assert not any("unemployment limit" in item.label for item in tracker.deadlines)


def test_stem_opt_counts_150_days_from_the_first_opt_start():
    rows = [*F1_ON_OPT]
    rows[6] = ("ead_category", "C3C", "EAD")

    assert "first day of your post-completion OPT" in _unavailable(deadlines.track(rows, TODAY))["Unemployment days on OPT"].reason

    rows.append(("entered_opt_first_start", "2025-06-01", "Entered by you"))
    count = _count(deadlines.track(rows, TODAY, jobs=[(date(2025, 6, 1), date(2026, 10, 3))]))
    assert (count.used, count.limit) == (31, 150)  # Oct 4 to Nov 3


def test_unemployment_before_opt_starts_is_zero():
    count = _count(deadlines.track(F1_ON_OPT, date(2026, 5, 1), jobs=[(date(2026, 6, 1), None)]))

    assert count.used == 0


# Cap-gap (T1.8).
CAP = [("entered_cap_fiscal_year", "2027", "Entered by you")]


def _cap(tracker):
    return next(item for item in tracker.deadlines if item.label == "End of your cap-gap extension")


def test_cap_gap_for_a_pending_petition_runs_to_april_1():
    item = _cap(deadlines.track([*F1_ON_OPT, *CAP, ("entered_cap_status", "pending", "Entered by you")], TODAY))

    assert item.due == date(2027, 4, 1)
    assert item.source.citation == "8 CFR 214.2(f)(5)(vii)"


def test_cap_gap_for_an_approved_petition_ends_at_the_earlier_start_date():
    rows = [*F1_ON_OPT, *CAP, ("entered_cap_status", "approved", "Entered by you"), ("i797_valid_from", "2026-10-01", "I-797")]

    assert _cap(deadlines.track(rows, TODAY)).due == date(2026, 10, 1)


def test_cap_gap_is_not_guessed_without_the_approval_or_after_it_ends():
    approved = deadlines.track([*F1_ON_OPT, *CAP, ("entered_cap_status", "approved", "Entered by you")], TODAY)
    ended = deadlines.track([*F1_ON_OPT, *CAP, ("entered_cap_status", "ended", "Entered by you")], TODAY)

    assert "I-797" in _unavailable(approved)["End of your cap-gap extension"].reason
    assert "right away" in _unavailable(ended)["End of your cap-gap extension"].reason
    assert not any(item.label == "End of your cap-gap extension" for item in ended.deadlines)


def test_cap_gap_entered_by_a_student_not_on_opt_is_still_calculated():
    assert _cap(deadlines.track([*F1_STUDENT, *CAP], TODAY)).due == date(2027, 4, 1)


# The 60 days after a job ends, for H-1B and the other statuses 8 CFR 214.1(l)(2) names.
def _job_loss(tracker):
    return next(item for item in tracker.deadlines if item.label == "End of the 60 days after your job ended")


def test_job_loss_is_60_days_after_the_last_day_of_work():
    rows = [("status_or_class", "H-1B", "I-797"), ("i797_valid_until", "2028-09-30", "I-797"),
            ("entered_last_work_day", "2026-10-15", "Entered by you")]

    item = _job_loss(deadlines.track(rows, TODAY))

    assert item.due == date(2026, 12, 14)
    assert "October 15, 2026, plus 60 days" in item.based_on


def test_job_loss_ends_with_the_approved_stay_if_that_comes_first():
    rows = [("status_or_class", "TN", "I-94"), ("i94_admit_until", "2026-11-30", "I-94"),
            ("i797_valid_until", "2028-09-30", "I-797"), ("entered_last_work_day", "2026-10-15", "Entered by you")]

    tracker = deadlines.track(rows, TODAY)

    assert _job_loss(tracker).due == date(2026, 11, 30)
    assert tracker.statuses_without_rules == []


def test_counts_reach_q_and_a():
    tracker = deadlines.track(F1_ON_OPT, TODAY, jobs=[(date(2026, 7, 1), date(2026, 9, 30))])

    rows = deadlines.as_profile_rows(tracker)

    assert ("tracker: Unemployment days on OPT used", "64", "Deadline tracker") in rows
    assert ("tracker: Unemployment days on OPT left", "26", "Deadline tracker") in rows


# The details page (T1.4, T1.8): facts that aren't on any document.
@pytest.fixture
def stored(monkeypatch):
    calls = {"saved": [], "added": [], "deleted": []}
    monkeypatch.setattr(profile, "current_fields", lambda user_id, document_type: {})
    monkeypatch.setattr(profile, "save_confirmed", lambda *args: calls["saved"].append(args))
    monkeypatch.setattr(profile, "add_job_period", lambda *args: calls["added"].append(args))
    monkeypatch.setattr(profile, "delete_job_period", lambda *args: calls["deleted"].append(args))
    return calls


def test_details_page_lists_jobs_without_employer_names(client, monkeypatch, stored):
    monkeypatch.setattr(profile, "job_periods", lambda user_id: [("3f0c1d1e-0000-4000-8000-000000000001", date(2026, 6, 1), None)])

    response = client.get("/tracker/details")

    assert response.status_code == 200
    assert "June 1, 2026 to now" in response.text
    assert "employer" not in re.sub(r"never employer names", "", response.text.lower()).replace("an employer filed", "")


def test_adding_a_job_checks_its_dates(client, stored):
    bad = client.post("/tracker/jobs", data={"start_date": "2026-09-01", "end_date": "2026-08-01"})
    missing = client.post("/tracker/jobs", data={"start_date": ""})
    good = client.post("/tracker/jobs", data={"start_date": "2026-06-01", "end_date": ""})

    assert bad.status_code == 400 and "be before the start date" in bad.text
    assert missing.status_code == 400 and "start date" in missing.text
    assert good.status_code == 303
    assert stored["added"] == [("user-1", date(2026, 6, 1), None)]


def test_deleting_a_job_needs_a_real_id(client, stored):
    assert client.post("/tracker/jobs/delete", data={"id": "1; drop table"}).status_code == 400
    assert client.post("/tracker/jobs/delete", data={"id": "3f0c1d1e-0000-4000-8000-000000000001"}).status_code == 303
    assert stored["deleted"] == [("user-1", "3f0c1d1e-0000-4000-8000-000000000001")]


def test_saving_details_keeps_only_valid_values_and_clears_blank_ones(client, stored):
    response = client.post("/tracker/details", data={
        "entered_cap_fiscal_year": "2027", "entered_cap_status": "pending", "entered_last_work_day": "2026-10-15",
    })

    assert response.status_code == 303
    (user_id, source, values, cleared), = stored["saved"]
    assert source == "Entered by you"
    assert values == {"entered_last_work_day": "2026-10-15", "entered_cap_fiscal_year": "2027", "entered_cap_status": "pending"}
    assert set(cleared) == {"entered_opt_first_start", "entered_no_jobs"}


def test_saving_details_rejects_bad_values_and_saves_nothing(client, stored):
    year = client.post("/tracker/details", data={"entered_cap_fiscal_year": "27", "entered_cap_status": "pending"})
    status = client.post("/tracker/details", data={"entered_cap_fiscal_year": "2027", "entered_cap_status": "maybe"})
    when = client.post("/tracker/details", data={"entered_last_work_day": "yesterday"})

    assert [r.status_code for r in (year, status, when)] == [400, 400, 400]
    assert stored["saved"] == []


def test_tracker_page_shows_the_unemployment_count(client, monkeypatch):
    monkeypatch.setattr(profile, "saved_rows", lambda user_id: F1_ON_OPT)
    monkeypatch.setattr(profile, "job_periods", lambda user_id: [("id", date(2026, 6, 1), date(2026, 6, 30))])

    text = re.sub(r"\s+", " ", client.get("/tracker").text)

    assert re.search(r"\d+ of 90 days used", text)
    assert "Job from June 1, 2026 to June 30, 2026" in text


def test_tracker_page_warns_when_a_deadlines_rule_is_blocked_by_a_court(client, monkeypatch):
    monkeypatch.setattr(profile, "saved_rows", lambda user_id: F1_ON_OPT)
    rules = rule_tracker.apply_reviewed(rule_tracker.group_federal_register([{
        "citation": "91 FR 44976", "type": "Rule", "publication_date": "2026-07-17", "effective_on": "2026-09-15",
        "regulation_id_numbers": ["1653-AA95"], "action": "Final rule.", "title": "Establishing a Fixed Time Period of Admission",
        "document_number": "2026-1", "html_url": "https://www.federalregister.gov/d/2026-1", "abstract": "",
    }]), [{
        "rule": "1653-AA95", "kind": "court_order", "citation": "No. 1:26-cv-13799", "title": "Presidents' Alliance v. DHS",
        "url": "https://www.govinfo.gov/app/details/x", "date": "2026-09-14", "court": "D. Mass.",
        "scope": "Nationwide, whole rule.", "affects": ["8 CFR 214.2"], "checked_by": "Reviewer", "checked_on": "2026-11-03",
    }])
    monkeypatch.setattr(rule_tracker, "load", lambda user_id: rules)

    page = client.get("/tracker").text

    assert "End of the 30 days after your OPT ends" in page
    assert "Blocked by a court" in page
    assert "Nationwide, whole rule." in page
