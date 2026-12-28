import json
import re
from pathlib import Path

from app import answers
from scripts.run_qa_test_set import score

ROOT = Path(__file__).parent.parent
TEST_SET = json.loads((ROOT / "tests" / "qa_test_set.json").read_text(encoding="utf-8"))
STATUS_GROUPS = {
    "Students and exchange", "Work", "Visitors and transit", "Family and fiancé(e)",
    "Green card path", "Humanitarian", "Diplomatic and other", "No current status",
}


def test_every_status_group_has_answerable_questions():
    groups = {item["group"] for item in TEST_SET if item["kind"] == "answerable"}

    assert groups == STATUS_GROUPS


def test_set_includes_unanswerable_citizen_and_referral_cases():
    kinds = [item["kind"] for item in TEST_SET]

    assert kinds.count("unanswerable") >= 5
    assert "citizen" in kinds
    assert "referral" in kinds


def test_answerable_items_have_citations_and_a_valid_fact_pattern():
    for item in TEST_SET:
        if item["kind"] == "answerable":
            assert item["citations"], item["question"]
            re.compile(item["fact"])


def _result(statements=(), citations=(), **flags):
    result = answers.Answer(**flags)
    result.statements = [answers.Statement(text, 1) for text in statements]
    result.citations = [answers.Citation(1, c, "", "", "in_effect", None) for c in citations]
    return result


ITEM = {"kind": "answerable", "citations": ["8 CFR 214.2"], "fact": r"\b90\b"}


def test_scoring_rules():
    assert score(ITEM, _result(["Up to 90 days."], ["8 CFR 214.2"])) == "right"
    assert score(ITEM, _result(["Up to 60 days."], ["8 CFR 214.2"])) == "check"
    assert score(ITEM, _result(["Up to 90 days."], ["8 CFR 214.1"])) == "check"
    assert score(ITEM, _result()) == "missed"
    assert score(ITEM, _result(unavailable=True)) == "unavailable"
    assert score({"kind": "unanswerable"}, _result(["Something."], ["8 CFR 214.2"])) == "made_up"
    assert score({"kind": "unanswerable"}, _result()) == "right"
    assert score({"kind": "citizen"}, _result(declined_citizen=True)) == "right"
    assert score({"kind": "referral"}, _result(referral="attorney")) == "right"
