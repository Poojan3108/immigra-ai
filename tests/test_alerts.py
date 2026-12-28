import pytest

from app import ai, alerts, rule_tracker

SOURCE = (
    "SUMMARY: The Department of Homeland Security (DHS) is amending its regulations to change the admission period "
    "in the F, J, and I classifications from duration of status to an admission for a fixed time period. "
    "DATES: This final rule is effective September 15, 2026. Comments must be submitted on or before November 10, 2026."
)
STATUS_TYPES = [("F-1", "F-1 student"), ("F-2", "F-2 dependent"), ("J-1", "J-1 exchange visitor"), ("I", "I media"),
                ("H-1B", "H-1B specialty occupation worker"), ("TPS", "Temporary Protected Status"),
                ("F-1-OPT", "F-1 on OPT")]
CLASSES = "the F, J, and I classifications"


@pytest.mark.parametrize("code, quote, named", [
    ("F-1", CLASSES, True),
    ("J-1", CLASSES, True),
    ("I", CLASSES, True),
    ("H-1B", CLASSES, False),
    ("F-1", "an F-1 student may", True),
    ("F-2", "an F-1 student may", False),
    ("H-1B", "petitions for H-1B workers", True),
    ("TPS", "aliens granted Temporary Protected Status", True),
    ("TPS", "the F classification", False),
    ("F-1-OPT", "students on optional practical training", True),
    ("F-1-OPT", "the F classification", False),
    ("I", "I will not", False),
])
def test_names_status(code, quote, named):
    assert alerts.names_status(code, quote) is named


def _reply(monkeypatch, reply):
    monkeypatch.setattr(ai, "text_json", lambda prompt, max_tokens: reply)


def test_only_quoted_points_and_named_statuses_are_kept(monkeypatch):
    _reply(monkeypatch, {
        "statuses": [
            {"code": "F-1", "quote": "the F, J, and I classifications"},
            {"code": "H-1B", "quote": "the F, J, and I classifications"},
            {"code": "J-1", "quote": "the J-1 program is ending"},
            {"code": "MADE-UP", "quote": "the F, J, and I classifications"},
            {"code": "f-1", "quote": "the F, J, and I classifications"},
        ],
        "summary": [
            {"text": "F, J and I admissions become a fixed period.", "quote": "change the admission period in the F, J, and I classifications"},
            {"text": "Students must leave in 30 days.", "quote": "students must leave within 30 days"},
        ],
        "do": [
            {"text": "Comment by November 10, 2026.", "quote": "Comments must be submitted on or before November 10, 2026"},
            {"text": "Comment by November 12, 2026.", "quote": "Comments must be submitted on or before November 10, 2026"},
        ],
        "dont": "not a list",
    })

    found = alerts.explain("Fixed Time Period", "91 FR 44976", rule_tracker.IN_EFFECT, "In effect since September 15, 2026.",
                           SOURCE, STATUS_TYPES)

    assert [code for code, _ in found.statuses] == ["F-1"]
    assert [p.text for p in found.summary] == ["F, J and I admissions become a fixed period."]
    assert [p.text for p in found.do] == ["Comment by November 10, 2026."]
    assert found.dont == []
    assert found.stage == ["In effect since September 15, 2026."]


def test_a_point_naming_a_status_the_source_doesnt_is_dropped(monkeypatch):
    _reply(monkeypatch, {"summary": [
        {"text": "H-1B workers get a fixed period.", "quote": "change the admission period in the F, J, and I classifications"},
    ]})

    found = alerts.explain("t", "c", rule_tracker.IN_EFFECT, "n", SOURCE, STATUS_TYPES)

    assert found.summary == []


@pytest.mark.parametrize("stage, phrase", [
    (rule_tracker.PROPOSED, "Don't act as if this proposal is already law"),
    (rule_tracker.FINAL_NOT_EFFECTIVE, "before its effective date"),
    (rule_tracker.BLOCKED, "while the court order stands"),
    (rule_tracker.UNCLEAR, "until its status is clear"),
])
def test_the_stage_and_its_donts_come_from_the_tracker_not_the_model(monkeypatch, stage, phrase):
    _reply(monkeypatch, {})

    found = alerts.explain("t", "c", stage, "Note.", SOURCE, STATUS_TYPES)

    assert any(phrase in text for text in found.stage_donts)
    assert found.stage[0].startswith("Note.")


def test_no_source_text_means_no_model_call(monkeypatch):
    monkeypatch.setattr(ai, "text_json", lambda *a, **k: pytest.fail("called the model with nothing to explain"))

    found = alerts.explain("t", "c", rule_tracker.PROPOSED, "Proposed only, not law.", "", STATUS_TYPES)

    assert found.summary == [] and found.statuses == [] and found.stage


def test_excerpt_starts_at_the_summary():
    body = "Federal Register boilerplate ... SUMMARY: The point. DATES: Soon."
    assert alerts.excerpt(body) == "SUMMARY: The point. DATES: Soon."
    assert alerts.excerpt("No summary heading here.") == "No summary heading here."


NAMES = dict(STATUS_TYPES) | {"ASYLEE": "Asylee"}


@pytest.mark.parametrize("change, person, matched", [
    (["F-1"], ["F-1"], True),
    (["F-1-OPT"], ["F-1"], True),
    (["F-1"], ["F-1-OPT"], True),
    (["F-1"], ["F-2"], False),
    (["H-1B"], ["H-1"], False),
    (["ASYLEE"], ["Asylee"], True),
    ([], ["F-1"], False),
    (["J-1"], [], False),
])
def test_affects(change, person, matched):
    assert alerts.affects(change, person, NAMES) is matched


def test_a_model_outage_leaves_the_change_waiting(monkeypatch):
    calls = []

    class Connection:
        def __init__(self):
            self.rows = []

        def execute(self, sql, params=None):
            calls.append(sql)
            if "from public.rule_changes" in sql:
                self.rows = [("id1", "Rule", "91 FR 1", "Doc", rule_tracker.PROPOSED, "n", SOURCE, None)]
            elif "status_types" in sql:
                self.rows = STATUS_TYPES
            return self

        def fetchall(self):
            return self.rows

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(alerts, "admin_connection", Connection)
    monkeypatch.setattr(ai, "text_json", lambda *a, **k: (_ for _ in ()).throw(ai.AIUnavailable()))

    assert alerts.explain_pending(pause=lambda seconds: None) == 0
    assert not any(sql.lstrip().startswith("update") for sql in calls)


# Delivery and history (A1.10)

from contextlib import contextmanager  # noqa: E402
from datetime import UTC, date, datetime  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app import auth, deadlines, email_sender, profile  # noqa: E402
from app.main import ACCESS_COOKIE, app  # noqa: E402

APPROVED = datetime(2026, 11, 4, 12, tzinfo=UTC)
EXPLANATION = {
    "stage": ["Proposed only, not law. Proposed September 11, 2026. Nothing changes unless a final rule is published."],
    "stage_donts": ["Don't act as if this proposal is already law. It may change or never take effect."],
    "summary": [{"text": "DHS proposes to end the 60-day grace period.", "quote": "an up to 60-day grace period"}],
    "do": [{"text": "Comment by November 10, 2026.", "quote": "on or before November 10, 2026"}],
    "dont": [], "statuses": [],
}
F1_ROWS = [("status_or_class", "F-1", "I-20")]


def _row(change_id, rule_id, statuses, reviewed=APPROVED, title="Grace period"):
    return (change_id, rule_id, "Rule", "new_document", "91 FR 57807", title, "https://www.federalregister.gov/d/x",
            None, rule_tracker.PROPOSED, "n", date(2026, 9, 11), date(2026, 11, 4), statuses, EXPLANATION, reviewed)


class FakeConnection:
    def __init__(self, rows, setting=None, sent=(), since=APPROVED):
        self.rows, self.setting, self.sent, self.since = rows, setting, list(sent), since
        self.inserted, self.result = [], []

    def execute(self, sql, params=None):
        if "status_types" in sql:
            self.result = [("F-1", "F-1 student"), ("H-1B", "H-1B worker")]
        elif "from public.rule_changes" in sql:
            self.result = self.rows
        elif "select all_changes" in sql:
            self.result = [self.setting] if self.setting else []
        elif "select email_since" in sql:
            self.result = [(self.since,)]
        elif "from public.alerts_sent" in sql:
            self.result = [(change_id,) for change_id in self.sent]
        elif sql.startswith("insert into public.alerts_sent"):
            self.inserted.append(params)
        return self

    def fetchall(self):
        return self.result

    def fetchone(self):
        return self.result[0] if self.result else None


def _patch_transaction(monkeypatch, module, connection):
    @contextmanager
    def transaction(user_id):
        yield connection

    monkeypatch.setattr(module, "user_transaction", transaction)


def test_history_shows_matching_changes_and_marks_follow_ups():
    rows = [_row("c3", "rule-a", ["F-1"]), _row("c2", "rule-b", ["H-1B"]), _row("c1", "rule-a", ["F-1"])]

    mine = alerts.history(FakeConnection(rows), ["F-1"], show_all=False)
    every = alerts.history(FakeConnection(rows), ["F-1"], show_all=True)

    assert [(c.id, c.follow_up) for c in mine] == [("c3", True), ("c1", False)]
    assert [(c.id, c.matches) for c in every] == [("c3", True), ("c2", False), ("c1", True)]


def test_the_email_names_nothing_about_the_change():
    text = alerts.message(2)

    assert "/alerts" in text and "2 official updates" in text
    for detail in ("F-1", "grace", "91 FR", "proposed"):
        assert detail not in text and detail not in alerts.SUBJECT


def test_notify_emails_new_matching_changes_once(monkeypatch):
    connection = FakeConnection(
        [_row("new", "rule-a", ["F-1"]), _row("other", "rule-b", ["H-1B"]), _row("old", "rule-c", ["F-1"]),
         _row("before", "rule-d", ["F-1"], reviewed=datetime(2026, 10, 1, tzinfo=UTC))],
        setting=(False, True), sent=["old"],
    )
    _patch_transaction(monkeypatch, alerts, connection)
    monkeypatch.setattr(profile, "saved_rows", lambda user_id: F1_ROWS)
    sent = []
    monkeypatch.setattr(email_sender, "send", lambda to, subject, text: sent.append((to, text)) or True)

    assert alerts.notify("user-1", "person@example.com") is True
    assert [to for to, _ in sent] == ["person@example.com"] and "An official update" in sent[0][1]
    assert connection.inserted == [("user-1", "new")]


def test_notify_with_nothing_new_sends_nothing(monkeypatch):
    _patch_transaction(monkeypatch, alerts, FakeConnection([_row("old", "rule-a", ["F-1"])], setting=(False, True), sent=["old"]))
    monkeypatch.setattr(profile, "saved_rows", lambda user_id: F1_ROWS)
    monkeypatch.setattr(email_sender, "send", lambda *a: pytest.fail("sent an email with nothing new"))

    assert alerts.notify("user-1", "person@example.com") is None


def test_a_failed_email_is_not_marked_sent(monkeypatch):
    connection = FakeConnection([_row("new", "rule-a", ["F-1"])], setting=(False, True))
    _patch_transaction(monkeypatch, alerts, connection)
    monkeypatch.setattr(profile, "saved_rows", lambda user_id: F1_ROWS)
    monkeypatch.setattr(email_sender, "send", lambda *a: False)

    assert alerts.notify("user-1", "person@example.com") is False
    assert connection.inserted == []


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(auth, "get_user", lambda token: auth.User("user-1", "person@example.com"))
    monkeypatch.setattr(profile, "saved_rows", lambda user_id: F1_ROWS)
    client = TestClient(app, follow_redirects=False)
    client.cookies.set(ACCESS_COOKIE, "good-access")
    return client


def _page_connection(monkeypatch, connection):
    from app import main

    _patch_transaction(monkeypatch, main, connection)


def test_alerts_page_needs_an_account():
    assert TestClient(app, follow_redirects=False).get("/alerts").headers["location"] == "/login"


def test_alerts_page_shows_the_stage_quotes_and_source(client, monkeypatch):
    _page_connection(monkeypatch, FakeConnection([_row("c1", "rule-a", ["F-1"])]))

    page = client.get("/alerts").text

    assert "Proposed only" in page and "act as if this proposal is already law" in page
    assert "an up to 60-day grace period" in page
    assert "91 FR 57807" in page and "This includes a status in your documents." in page
    assert "not legal advice" in page


def test_alerts_page_never_says_a_change_does_not_affect_you(client, monkeypatch):
    _page_connection(monkeypatch, FakeConnection([_row("c1", "rule-b", ["H-1B"])]))

    page = client.get("/alerts").text

    assert "mean no change affects you" in page
    assert "Grace period" not in page
    assert "Grace period" in client.get("/alerts?show=all").text


def test_saving_alert_settings(client, monkeypatch):
    saved = []
    monkeypatch.setattr(alerts, "save_settings", lambda user_id, all_changes, email: saved.append((user_id, all_changes, email)))

    response = client.post("/alerts/settings", data={"email": "yes"})

    assert response.status_code == 303 and response.headers["location"] == "/alerts?saved=1"
    assert saved == [("user-1", False, True)]


def test_send_alerts_task_needs_the_secret(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "cron_secret", None)
    monkeypatch.setattr(alerts, "send_emails", lambda: pytest.fail("ran without the secret"))

    assert TestClient(app).get("/tasks/send-alerts").status_code == 404



# Deadlines (A1.11)

FIXED_PERIOD = rule_tracker.TrackedRule(
    "1653-AA95", "Fixed Time Period of Admission", rins=["1653-AA95"], affects=[],
    documents=[rule_tracker.RuleDocument(rule_tracker.FINAL_RULE, "91 FR 44976", "Fixed", "https://x", date(2026, 7, 17),
                                         date(2026, 9, 15))],
)
GRACE_TEXT = "DHS proposes to remove regulations at 8 CFR 214.1(l)(2) to restore its previous policy."


@pytest.mark.parametrize("rule_id, citation, text, deadline_citation, deadline_rule, touched", [
    # The same tracked rule as the deadline's rule, through a later document such as a court order.
    ("1653-AA95", "No. 1:26-cv-13799", "", "8 CFR 214.2(f)(5)(v)", "91 FR 44976", True),
    # A change whose own text names the deadline's section.
    ("1615-AD22", "91 FR 57807", GRACE_TEXT, "8 CFR 214.1(l)(2)", None, True),
    ("1615-AD22", "91 FR 57807", GRACE_TEXT, "8 CFR 214.2(f)(5)(v)", None, False),
    # A printed date on a document rests on no rule.
    ("1615-AD22", "91 FR 57807", GRACE_TEXT, "Your I-20", None, False),
])
def test_touches(rule_id, citation, text, deadline_citation, deadline_rule, touched):
    assert alerts.touches(rule_id, citation, text, [FIXED_PERIOD], deadline_citation, deadline_rule) is touched


def test_a_rule_known_to_affect_a_section_touches_its_deadlines():
    rule = rule_tracker.TrackedRule("r", "t", affects=["8 CFR 214.2"], documents=[])

    assert alerts.touches("r", "No. 1", "", [rule], "8 CFR 214.2(f)(5)(v)", None)


def test_the_reviewer_sees_which_tracked_deadlines_may_change():
    found = alerts.deadlines_resting_on("1615-AD22", "91 FR 57807", GRACE_TEXT, [])

    assert found and all("214.1(l)(2)" in item for item in found)


def test_deadline_updates_keep_recent_changes_only():
    recent = _row("new", "1653-AA95", ["F-1"])
    old = _row("old", "1653-AA95", ["F-1"], reviewed=datetime(2026, 1, 1, tzinfo=UTC))
    changes = [alerts.ApprovedChange(*recent), alerts.ApprovedChange(*old)]
    source = deadlines.Source("8 CFR 214.2(f)(5)(v)", rule="91 FR 44976")

    updates = alerts.deadline_updates(changes, [FIXED_PERIOD], date(2026, 11, 10))

    assert [c.id for c in updates(source)] == ["new"]
    assert updates(None) == []


def test_tracker_page_notes_an_official_update_behind_a_deadline(monkeypatch):
    from app import rule_tracker as tracker_module

    monkeypatch.setattr(auth, "get_user", lambda token: auth.User("user-1", "person@example.com"))
    monkeypatch.setattr(profile, "saved_rows", lambda user_id: [
        ("status_or_class", "F-1", "I-20"), ("i20_program_end", "2027-05-15", "I-20"),
    ])
    monkeypatch.setattr(profile, "job_periods", lambda user_id: [])
    monkeypatch.setattr(profile, "reminders_enabled", lambda user_id: False)
    monkeypatch.setattr(tracker_module, "load", lambda user_id: [FIXED_PERIOD])
    change = alerts.ApprovedChange(*_row("c1", "1653-AA95", ["F-1"], title="Court order on fixed admission periods"))
    change.reviewed_at = datetime.now(UTC)
    monkeypatch.setattr(alerts, "approved_changes", lambda user_id: [change])
    client = TestClient(app, follow_redirects=False)
    client.cookies.set(ACCESS_COOKIE, "good-access")

    page = client.get("/tracker").text

    assert "Official update:</strong> Court order on fixed admission periods" in page
    assert "read the update before relying on this one" in page
