from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import email_sender, rule_tracker, watch
from app.config import settings
from app.main import app

LAST_RUN = date(2026, 11, 2)
TODAY = date(2026, 11, 3)


def _raw(citation, kind="Rule", published="2026-07-17", effective="2026-09-15", rins=("1653-AA95",),
         action="Final rule.", title="Fixed Time Period of Admission"):
    return {
        "citation": citation, "type": kind, "publication_date": published, "effective_on": effective,
        "regulation_id_numbers": list(rins), "action": action, "title": title,
        "document_number": citation.replace(" ", "-"), "html_url": f"https://www.federalregister.gov/d/{citation}",
        "abstract": "",
    }


PROPOSAL = _raw("90 FR 42070", "Proposed Rule", "2025-08-28", None, action="Proposed rule.")
FINAL = _raw("91 FR 44976")


def _rules(*documents, reviewed=()):
    return rule_tracker.apply_reviewed(rule_tracker.group_federal_register(list(documents)), list(reviewed))


def test_nothing_new_means_no_change():
    assert watch.find_changes(_rules(PROPOSAL, FINAL), _rules(PROPOSAL, FINAL), LAST_RUN, TODAY) == []


def test_a_final_rule_after_a_proposal_is_one_stage_change_not_two():
    changes = watch.find_changes(_rules(PROPOSAL), _rules(PROPOSAL, FINAL), LAST_RUN, TODAY)

    assert [(c.kind, c.citation, c.from_stage, c.to_stage) for c in changes] == [
        ("stage_change", "91 FR 44976", rule_tracker.PROPOSED, rule_tracker.IN_EFFECT),
    ]


def test_a_rule_taking_effect_on_its_date_is_a_change_with_no_new_document():
    pending = _raw("91 FR 61940", effective="2026-11-03", rins=("1615-AC93",), title="EB-5 Fee Rule")

    changes = watch.find_changes(_rules(pending), _rules(pending), LAST_RUN, TODAY)

    assert [(c.kind, c.citation, c.from_stage, c.to_stage) for c in changes] == [
        ("stage_change", "91 FR 61940", rule_tracker.FINAL_NOT_EFFECTIVE, rule_tracker.IN_EFFECT),
    ]


def test_a_brand_new_proposal_is_a_new_document():
    new = _raw("91 FR 64566", "Proposed Rule", "2026-11-03", None, rins=("1653-AA99",), action="Proposed rule.",
               title="Optional Practical Training Fees")

    changes = watch.find_changes(_rules(FINAL), _rules(FINAL, new), LAST_RUN, TODAY)

    assert [(c.kind, c.citation, c.from_stage, c.to_stage) for c in changes] == [
        ("new_document", "91 FR 64566", None, rule_tracker.PROPOSED),
    ]


def test_corrections_and_ratifications_never_become_changes():
    correction = _raw("91 FR 45637", published="2026-10-01", action="Correcting amendment.")
    ratification = _raw("91 FR 2285", published="2026-10-02", action="Ratification.", title="Ratification of Department Action")

    assert watch.find_changes(_rules(FINAL), _rules(FINAL, correction, ratification), LAST_RUN, TODAY) == []


def test_a_reviewed_court_order_is_a_stage_change_to_blocked():
    order = {
        "rule": "1653-AA95", "kind": "court_order", "citation": "No. 1:26-cv-13799", "title": "Presidents' Alliance v. DHS",
        "url": "https://www.govinfo.gov/app/details/x", "date": "2026-09-14", "court": "D. Mass.", "scope": "Nationwide.",
        "affects": ["8 CFR 214.2"], "checked_by": "Reviewer", "checked_on": "2026-11-03",
    }

    changes = watch.find_changes(_rules(FINAL), _rules(FINAL, reviewed=[order]), LAST_RUN, TODAY)

    assert [(c.kind, c.citation, c.to_stage) for c in changes] == [("stage_change", "No. 1:26-cv-13799", rule_tracker.BLOCKED)]
    assert "Nationwide." in changes[0].note
    # The explanation is written from the reviewed entry's own words.
    assert changes[0].source_text == "Presidents' Alliance v. DHS D. Mass. Nationwide."


def test_a_lifted_court_order_is_a_follow_up_change_back():
    order = {
        "rule": "1653-AA95", "kind": "court_order", "citation": "No. 1:26-cv-13799", "title": "Presidents' Alliance v. DHS",
        "url": "https://www.govinfo.gov/app/details/x", "date": "2026-09-14", "court": "D. Mass.", "scope": "Nationwide.",
        "affects": [], "checked_by": "Reviewer", "checked_on": "2026-11-03",
    }
    lifted = {**order, "ends_on": "2026-11-03"}

    changes = watch.find_changes(_rules(FINAL, reviewed=[order]), _rules(FINAL, reviewed=[lifted]), LAST_RUN, TODAY)

    assert [(c.from_stage, c.to_stage) for c in changes] == [(rule_tracker.BLOCKED, rule_tracker.IN_EFFECT)]


def test_a_rule_whose_id_changes_is_still_recognized():
    joint = _raw("91 FR 50000", published="2026-10-01", rins=("1615-AA00", "1653-AA95"), title="Joint follow-up")

    changes = watch.find_changes(_rules(PROPOSAL, FINAL), _rules(PROPOSAL, FINAL, joint), LAST_RUN, TODAY)

    assert [(c.kind, c.citation) for c in changes] == [("new_document", "91 FR 50000")]


NOW = datetime(2026, 11, 3, 12, tzinfo=UTC)


def test_health_flags_a_watcher_that_never_ran_failed_or_went_quiet():
    assert watch.problems([], NOW) == ["federal_register has never run"]
    assert watch.problems([(NOW - timedelta(hours=2), True, None)], NOW) == []
    failed = watch.problems([(NOW - timedelta(hours=1), False, "ConnectError"), (NOW - timedelta(hours=25), True, None)], NOW)
    assert failed == ["federal_register last run failed: ConnectError"]
    quiet = watch.problems([(NOW - timedelta(hours=40), True, None)], NOW)
    assert quiet == ["federal_register has had no successful run in 36 hours"]


def test_alarm_goes_to_the_admin_and_names_only_the_problem(monkeypatch):
    sent = []
    monkeypatch.setattr(settings, "admin_email", "admin@example.com")
    monkeypatch.setattr(email_sender, "send", lambda to, subject, text: sent.append((to, subject, text)) or True)

    assert watch.alarm(["federal_register last run failed: ConnectError"])

    [(to, subject, text)] = sent
    assert to == "admin@example.com" and subject == watch.ALARM_SUBJECT
    assert text.endswith("- federal_register last run failed: ConnectError")


def test_alarm_without_an_admin_address_is_logged_not_lost(monkeypatch, caplog):
    monkeypatch.setattr(settings, "admin_email", None)

    assert not watch.alarm(["federal_register has never run"])
    assert "watcher_alarm_no_recipient" in caplog.text


@pytest.mark.parametrize("path", ["/tasks/watch", "/tasks/watcher-health"])
def test_scheduled_runs_need_the_secret(path, monkeypatch):
    monkeypatch.setattr(settings, "cron_secret", None)
    monkeypatch.setattr(watch, "run", lambda: pytest.fail("ran without the secret"))
    monkeypatch.setattr(watch, "health", lambda: pytest.fail("ran without the secret"))

    assert TestClient(app).get(path, headers={"Authorization": "Bearer guess"}).status_code == 404


def test_health_endpoint_reports_problems_for_an_uptime_monitor(monkeypatch):
    monkeypatch.setattr(watch, "health", lambda: ["federal_register has had no successful run in 36 hours"])

    response = TestClient(app).get("/health/watchers")

    assert response.status_code == 503
    assert response.text == "federal_register has had no successful run in 36 hours"


def test_health_check_task_sends_the_alarm(monkeypatch):
    from pydantic import SecretStr

    alarms = []
    monkeypatch.setattr(settings, "cron_secret", SecretStr("s3cret"))
    monkeypatch.setattr(watch, "health", lambda: ["federal_register has never run"])
    monkeypatch.setattr(watch, "alarm", lambda found: alarms.append(found) or True)

    response = TestClient(app).get("/tasks/watcher-health", headers={"Authorization": "Bearer s3cret"})

    assert response.status_code == 503
    assert alarms == [["federal_register has never run"]]


@pytest.mark.integration
def test_users_see_only_approved_changes_and_never_watcher_runs():
    import uuid

    import psycopg

    from app.db import admin_connection, user_transaction

    key = f"test-{uuid.uuid4()}"
    with admin_connection() as connection:
        for status in ("pending", "approved"):
            connection.execute(
                "insert into public.rule_changes (rule_id, rule_title, kind, citation, document_title, url, to_stage, "
                "note, detected_on, review_status) values (%s, 't', 'new_document', %s, 't', 'https://x', 'proposed', "
                "'n', current_date, %s)",
                (key, status, status),
            )
    try:
        with user_transaction(str(uuid.uuid4())) as connection:
            seen = connection.execute("select review_status from public.rule_changes where rule_id = %s", (key,)).fetchall()
        assert seen == [("approved",)]
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with user_transaction(str(uuid.uuid4())) as connection:
                connection.execute("select * from public.watcher_runs")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with user_transaction(str(uuid.uuid4())) as connection:
                connection.execute("update public.rule_changes set review_status = 'approved'")
    finally:
        with admin_connection() as connection:
            connection.execute("delete from public.rule_changes where rule_id = %s", (key,))
