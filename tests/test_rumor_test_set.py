from collections import Counter

from app import rumors
from scripts.run_rumor_test_set import cases, score

VERDICTS = set(rumors.VERDICT_LABELS)
REASONS = {rumors.FALSE, rumors.UNVERIFIABLE, rumors.WITHDRAWN, rumors.UNCLEAR, rumors.NOT_A_RULE}


def test_every_case_is_complete_and_uses_known_verdicts():
    ids = [case["id"] for case in cases()]
    assert len(ids) == len(set(ids))
    for case in cases():
        assert case["text"].strip() and case["why"].strip(), case["id"]
        assert len(case["text"]) <= rumors.MAX_TEXT_CHARACTERS
        assert 1 <= len(case["expected"]) <= rumors.MAX_CLAIMS
        for item in case["expected"]:
            assert item["verdict"] in VERDICTS, case["id"]
            if item["verdict"] == rumors.FALSE_OR_UNVERIFIABLE:
                assert item["reason"] in REASONS, case["id"]


def test_set_covers_each_stage_with_mixed_language_and_partly_true_forwards():
    counts = Counter(item["verdict"] for case in cases() for item in case["expected"])
    reasons = Counter(item.get("reason") for case in cases() for item in case["expected"])
    for verdict in (rumors.CONFIRMED, rumors.FINAL_NOT_EFFECTIVE, rumors.PROPOSED):
        assert counts[verdict] >= 2, verdict
    assert counts[rumors.BLOCKED] >= 1
    assert reasons[rumors.FALSE] >= 3 and reasons[rumors.UNVERIFIABLE] >= 3 and reasons[rumors.NOT_A_RULE] >= 1
    assert any(len({item["verdict"] for item in case["expected"]}) > 1 for case in cases())
    assert any(not case["text"].isascii() or "hai" in case["text"] for case in cases())


def test_claims_are_matched_by_verdict_whatever_their_order():
    expected = [{"verdict": "proposed"}, {"verdict": "false_or_unverifiable", "reason": "false"}]
    actual = [{"verdict": "false_or_unverifiable", "reason": "false"}, {"verdict": "proposed", "reason": None}]

    assert [hit for _, hit in score(expected, actual)] == [True, True]


def test_a_wrong_reason_or_a_reused_claim_is_a_miss():
    expected = [{"verdict": "false_or_unverifiable", "reason": "false"}, {"verdict": "proposed"}, {"verdict": "proposed"}]
    actual = [{"verdict": "false_or_unverifiable", "reason": "unverifiable"}, {"verdict": "proposed", "reason": None}]

    assert [hit for _, hit in score(expected, actual)] == [False, True, False]


def test_in_a_forward_a_wrong_verdict_cant_fill_another_claims_place():
    expected = [{"verdict": "false_or_unverifiable", "reason": "false", "match": "36"}, {"verdict": "confirmed", "match": "90"}]
    actual = [
        {"verdict": "confirmed", "reason": None, "claim": "STEM OPT is now 36 months"},
        {"verdict": "false_or_unverifiable", "reason": "unverifiable", "claim": "OPT students can only be unemployed 90 days"},
    ]

    assert [hit for _, hit in score(expected, actual)] == [False, False]


def test_forwards_with_several_claims_name_a_word_for_each():
    for case in cases():
        if len(case["expected"]) > 1:
            assert all(item.get("match") for item in case["expected"]), case["id"]
