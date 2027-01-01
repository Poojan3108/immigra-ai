import json
import re
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import alerts, auth, profile, rule_tracker, travel
from app.main import ACCESS_COOKIE, app

SCENARIOS = json.loads((Path(__file__).parent / "travel_scenarios.json").read_text(encoding="utf-8"))
TODAY = date.fromisoformat(SCENARIOS["today"])
USER = auth.User("user-1", "person@example.com")


def _trip(raw: dict) -> travel.Trip:
    return travel.Trip(date.fromisoformat(raw["leave_on"]), date.fromisoformat(raw["return_on"]), raw.get("destination", ""))


def _plan(scenario: dict) -> travel.Plan:
    rows = [tuple(row) for row in scenario["profile"]]
    return travel.plan_trip(rows, _trip(scenario["trip"]), travel.Answers(**scenario.get("answers", {})), TODAY)


def _labels(plan: travel.Plan, level: str) -> list[str]:
    return [item.label for item in plan.items if item.level == level]


def _has(texts: list[str], wanted: str) -> bool:
    return any(wanted.lower() in text.lower() for text in texts)


@pytest.mark.parametrize("scenario", SCENARIOS["scenarios"], ids=[s["id"] for s in SCENARIOS["scenarios"]])
def test_travel_scenario(scenario):
    plan = _plan(scenario)
    expect = scenario["expect"]
    for level in ("stop", "warn", "ok"):
        for wanted in expect.get(level, []):
            assert _has(_labels(plan, level), wanted), (level, wanted, [(i.level, i.label) for i in plan.items])
    for wanted in expect.get("no_warn", []):
        assert not _has(_labels(plan, "warn"), wanted)
    if expect.get("no_stop"):
        assert _labels(plan, "stop") == [], _labels(plan, "stop")
    for wanted in expect.get("checklist", []):
        assert _has([item.label for item in plan.checklist], wanted), [item.label for item in plan.checklist]
    for wanted in expect.get("unavailable", []):
        assert _has([item.label + " " + item.reason for item in plan.unavailable], wanted)
    for wanted in expect.get("during_trip", []):
        assert _has([item.label for item in plan.during_trip], wanted)
    for wanted in expect.get("based_on", []):
        assert _has([item.based_on for item in plan.items], wanted)
    for wanted in expect.get("detail", []):
        assert _has([item.detail for item in plan.items], wanted)
    for status in expect.get("without_rules", []):
        assert status in plan.statuses_without_rules
    if "referral" in expect:
        assert bool(plan.referrals) == expect["referral"], plan.referrals
    if "steps_hidden" in expect:
        assert plan.steps_hidden == expect["steps_hidden"]
    if "needs_visa" in expect:
        assert plan.needs_visa == expect["needs_visa"]


def test_every_risk_and_step_names_its_source_or_document():
    for scenario in SCENARIOS["scenarios"]:
        plan = _plan(scenario)
        for item in plan.items + plan.checklist:
            assert item.source is not None and item.source.citation, (scenario["id"], item.label)


def test_rule_citations_point_to_official_sites():
    for name, raw in travel._data()["rules"].items():
        assert raw["citation"].startswith(("8 CFR", "22 CFR", "8 U.S.C.")), name
        assert raw["url"].startswith(("https://www.ecfr.gov/", "https://www.govinfo.gov/")), name


def test_trip_checks():
    assert travel.check_trip(travel.Trip(date(2027, 1, 10), date(2027, 1, 5)), TODAY) == ["The return date can't be before the leave date."]
    assert "The return date has already passed." in travel.check_trip(travel.Trip(date(2026, 12, 1), date(2026, 12, 10)), TODAY)
    assert travel.check_trip(travel.Trip(date(2027, 1, 5), date(2027, 1, 10), "x" * 81), TODAY)
    assert travel.check_trip(travel.Trip(date(2027, 1, 5), date(2027, 1, 10), "Canada"), TODAY) == []


def test_ead_categories_are_read_in_any_spelling():
    assert travel.ead_category({"ead_category": "(c)(9)"}) == "C9"
    assert travel.ead_category({"ead_category": "C09"}) == "C9"
    assert travel.ead_category({"ead_category": "A12"}) == "A12"
    assert travel.ead_category({"ead_category": "(c)(3)(B)"}) == ""


def test_only_checked_presidential_actions_are_shown(tmp_path, monkeypatch):
    actions = tmp_path / "actions.json"
    actions.write_text(json.dumps({"actions": [
        {"kind": "presidential_action", "title": "Checked", "checked_by": "Poojan", "checked_on": "2026-12-01"},
        {"kind": "presidential_action", "title": "Unchecked", "checked_by": "", "checked_on": ""},
        {"kind": "court_order", "title": "Order", "checked_by": "Poojan", "checked_on": "2026-12-01"},
    ]}), encoding="utf-8")
    monkeypatch.setattr(travel, "ACTIONS_FILE", actions)

    assert [a["title"] for a in travel.travel_restrictions()] == ["Checked"]


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(auth, "get_user", lambda token: USER)
    monkeypatch.setattr(profile, "job_periods", lambda user_id: [])
    monkeypatch.setattr(rule_tracker, "load", lambda user_id: [])
    monkeypatch.setattr(alerts, "approved_changes", lambda user_id: [])
    monkeypatch.setattr(travel, "saved_plans", lambda user_id: [])
    client = TestClient(app, follow_redirects=False)
    client.cookies.set(ACCESS_COOKIE, "good-access")
    return client


def _scenario(name: str) -> dict:
    return next(s for s in SCENARIOS["scenarios"] if s["id"] == name)


def test_travel_page_shows_a_plan_with_sources(client, monkeypatch):
    monkeypatch.setattr(profile, "saved_rows", lambda user_id: [tuple(r) for r in _scenario("opt_signature_too_old")["profile"]])

    response = client.post("/travel", data={"leave_on": "2027-02-01", "return_on": "2027-03-01", "destination": "India", "action": "check"})

    assert response.status_code == 200
    text = re.sub(r"\s+", " ", response.text)
    assert "Your travel signature will be too old when you come back" in text
    assert "8 CFR 214.2(f)(13)(ii)" in text
    assert "Documents to carry" in text


def test_travel_page_replaces_steps_with_a_referral(client, monkeypatch):
    monkeypatch.setattr(profile, "saved_rows", lambda user_id: [tuple(r) for r in _scenario("tps_steps_replaced_by_referral")["profile"]])

    response = client.post("/travel", data={"leave_on": "2027-01-05", "return_on": "2027-01-20", "action": "check"})

    text = re.sub(r"\s+", " ", response.text)
    assert "Talk to an immigration attorney" in text
    assert "we don't give step-by-step travel advice" in text
    assert "Documents to carry" not in text


def test_travel_page_rejects_bad_dates(client, monkeypatch):
    monkeypatch.setattr(profile, "saved_rows", lambda user_id: [])

    response = client.post("/travel", data={"leave_on": "2027-01-20", "return_on": "2027-01-05", "action": "check"})

    assert response.status_code == 400
    assert "be before the leave date" in response.text


def test_saving_stores_only_the_trip(client, monkeypatch):
    saved = []
    monkeypatch.setattr(travel, "save_plan", lambda user_id, trip: saved.append(trip) or "11111111-1111-1111-1111-111111111111")

    response = client.post("/travel", data={
        "leave_on": "2027-01-05", "return_on": "2027-01-20", "destination": "Canada", "return_port": "Buffalo",
        "pending_i485": "yes", "risk_history": "yes", "action": "save",
    })

    assert response.status_code == 303
    assert response.headers["location"] == "/travel?plan=11111111-1111-1111-1111-111111111111&saved=1"
    assert saved == [travel.Trip(date(2027, 1, 5), date(2027, 1, 20), "Canada", "Buffalo")]


def test_a_saved_trip_is_planned_again_when_opened(client, monkeypatch):
    plan_id = "11111111-1111-1111-1111-111111111111"
    monkeypatch.setattr(travel, "saved_plans", lambda user_id: [(plan_id, travel.Trip(date(2027, 1, 5), date(2027, 1, 15), "Mexico"))])
    monkeypatch.setattr(profile, "saved_rows", lambda user_id: [tuple(r) for r in _scenario("f1_expired_visa_mexico_10_days")["profile"]])

    response = client.get(f"/travel?plan={plan_id}&saved=1")

    text = re.sub(r"\s+", " ", response.text)
    assert "Trip saved" in text
    assert "Automatic visa revalidation may let you come back" in text
    assert "Delete this saved trip" in text


def test_an_unknown_saved_trip_is_not_found(client):
    response = client.get("/travel?plan=22222222-2222-2222-2222-222222222222")

    assert response.status_code == 404
