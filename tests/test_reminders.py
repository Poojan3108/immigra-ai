import re
from datetime import UTC, date, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from app import alerts, auth, deadlines, email_sender, profile, reminders, rule_tracker
from app.config import settings
from app.main import ACCESS_COOKIE, app
from tests.test_deadlines import F1_ON_OPT

USER = auth.User("user-1", "person@example.com")
# Nov 3, 2026 in New York.
NOW = datetime(2026, 11, 3, 15, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("days_left", "interval"),
    [(120, None), (91, None), (90, 90), (89, 90), (31, 90), (30, 30), (8, 30), (7, 7), (2, 7), (1, 1), (0, 1), (-1, None)],
)
def test_due_interval_picks_the_nearest_interval_only(days_left, interval):
    assert reminders.due_interval(days_left) == interval


def test_message_says_nothing_about_the_dates_or_status():
    text = reminders.message(3, 7)

    assert "3 dates you're tracking are coming up. The nearest is in 7 days." in text
    for private in ("OPT", "F-1", "EAD", "I-20", "H-1B", "2027", "visa", "status"):
        assert private not in text
    assert "/tracker" in text
    assert reminders.message(1, 1).startswith("Hello,\n\nA date you're tracking is coming up. The nearest is tomorrow.")


def test_a_changed_date_is_reminded_again():
    first = deadlines.track(F1_ON_OPT, date(2026, 11, 3)).deadlines[0]
    moved = deadlines.Deadline(first.label, date(2027, 1, 1), 0, "soon", first.based_on, first.source)

    assert reminders.deadline_hash("u", first) != reminders.deadline_hash("u", moved)
    assert reminders.deadline_hash("u", first) != reminders.deadline_hash("v", first)


@pytest.fixture
def person(monkeypatch):
    state = {"sent": set(), "emails": [], "accept": True}
    # Travel signature Feb 28, 2027 is 117 days off. A date 7 days off falls in the 7-day interval.
    rows = [*F1_ON_OPT, ("passport_expiry", "2026-11-10", "Passport")]
    monkeypatch.setattr(profile, "saved_rows", lambda user_id: rows)
    monkeypatch.setattr(profile, "job_periods", lambda user_id: [])
    monkeypatch.setattr(reminders, "_sent", lambda user_id: set(state["sent"]))
    monkeypatch.setattr(reminders, "_mark_sent", lambda user_id, items: state["sent"].update((h, i) for h, i, _ in items))

    def send(to, subject, text):
        state["emails"].append((to, subject, text))
        return state["accept"]

    monkeypatch.setattr(email_sender, "send", send)
    return state


def test_each_reminder_goes_out_once(person):
    assert reminders.remind("u", "person@example.com", "America/New_York", NOW) is True
    assert reminders.remind("u", "person@example.com", "America/New_York", NOW) is None

    (to, subject, text), = person["emails"]
    assert to == "person@example.com"
    assert subject == reminders.SUBJECT
    assert "The nearest is in 7 days." in text
    assert {interval for _, interval in person["sent"]} == {7}


def test_a_failed_send_is_not_marked_and_is_tried_again(person):
    person["accept"] = False

    assert reminders.remind("u", "person@example.com", "America/New_York", NOW) is False
    assert person["sent"] == set()
    person["accept"] = True
    assert reminders.remind("u", "person@example.com", "America/New_York", NOW) is True


def test_reminders_use_the_persons_own_date(person):
    # 03:00 UTC Nov 4 is still Nov 3 in California, where the passport date is 7 days off, but Nov 4 in India.
    late = datetime(2026, 11, 4, 3, 0, tzinfo=UTC)

    reminders.remind("a", "a@example.com", "America/Los_Angeles", late)
    reminders.remind("b", "b@example.com", "Asia/Kolkata", late)

    assert "in 7 days" in person["emails"][0][2]
    assert "in 6 days" in person["emails"][1][2]


def test_without_a_provider_nothing_is_sent(monkeypatch):
    monkeypatch.setattr(settings, "email_provider", "log")
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("no request should be made"))

    assert email_sender.send("person@example.com", "s", "t") is False


def test_resend_provider_sends_the_text(monkeypatch):
    calls = []
    monkeypatch.setattr(settings, "email_provider", "resend")
    monkeypatch.setattr(settings, "resend_api_key", __import__("pydantic").SecretStr("key"))
    monkeypatch.setattr(settings, "email_from", "Visa Assistant <reminders@example.com>")
    monkeypatch.setattr(httpx, "post", lambda url, **kwargs: calls.append((url, kwargs)) or httpx.Response(200))

    assert email_sender.send("person@example.com", "s", "t") is True
    (url, kwargs), = calls
    assert url == email_sender.RESEND_URL
    assert kwargs["json"]["to"] == ["person@example.com"]


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(auth, "get_user", lambda token: USER)
    monkeypatch.setattr(profile, "saved_rows", lambda user_id: F1_ON_OPT)
    monkeypatch.setattr(profile, "job_periods", lambda user_id: [])
    monkeypatch.setattr(rule_tracker, "load", lambda user_id: [])
    monkeypatch.setattr(alerts, "approved_changes", lambda user_id: [])
    client = TestClient(app, follow_redirects=False)
    client.cookies.set(ACCESS_COOKIE, "good-access")
    return client


def test_reminders_are_off_until_turned_on(client, monkeypatch):
    saved = []
    monkeypatch.setattr(profile, "reminders_enabled", lambda user_id: False)
    monkeypatch.setattr(profile, "set_reminders", lambda *args: saved.append(args))
    client.cookies.set("tz", "America/Chicago")

    page = re.sub(r"\s+", " ", client.get("/tracker").text)
    response = client.post("/tracker/reminders", data={"enabled": "yes"})

    assert "Email me before these dates" in page
    assert "90, 30, 7 and 1 day before" in page
    assert response.status_code == 303
    assert saved == [("user-1", True, "America/Chicago")]


def test_a_bad_time_zone_cookie_is_replaced_with_the_default(client, monkeypatch):
    saved = []
    monkeypatch.setattr(profile, "set_reminders", lambda *args: saved.append(args))
    client.cookies.set("tz", "Mars/Olympus")

    client.post("/tracker/reminders", data={"enabled": "no"})

    assert saved == [("user-1", False, "America/New_York")]


def test_reminder_run_needs_the_secret(monkeypatch):
    runs = []
    monkeypatch.setattr(reminders, "run", lambda: runs.append(1) or reminders.RunSummary(people=2, emails_sent=1))
    web = TestClient(app)

    monkeypatch.setattr(settings, "cron_secret", None)
    assert web.get("/tasks/send-reminders", headers={"Authorization": "Bearer "}).status_code == 404
    monkeypatch.setattr(settings, "cron_secret", __import__("pydantic").SecretStr("s3cret"))
    assert web.get("/tasks/send-reminders").status_code == 404
    assert web.get("/tasks/send-reminders", headers={"Authorization": "Bearer wrong"}).status_code == 404
    response = web.get("/tasks/send-reminders", headers={"Authorization": "Bearer s3cret"})

    assert response.status_code == 200
    assert response.text.startswith("2 people, 1 sent")
    assert runs == [1]
