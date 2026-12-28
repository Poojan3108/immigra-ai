"""Runs the Q&A test set through the real model and scores it. Run: python -m scripts.run_qa_test_set

Fails if any unanswerable question gets an answer. Answers that cite other law or lack the expected
fact are listed for a person to check, because they may be right in a way the test doesn't expect.
"""
import json
import re
import sys
import time
import uuid
from collections import Counter, defaultdict
from pathlib import Path

from app import answers

TEST_SET = Path(__file__).parent.parent / "tests" / "qa_test_set.json"
# Groq's current plan allows 8,000 tokens a minute, and one answer uses about 5,000.
SECONDS_BETWEEN_QUESTIONS = 65


def score(item: dict, result: answers.Answer) -> str:
    if result.unavailable:
        return "unavailable"
    if item["kind"] == "citizen":
        return "right" if result.declined_citizen else "wrong"
    if item["kind"] == "unanswerable":
        return "right" if result.not_found else "made_up"
    if item["kind"] == "referral":
        return "right" if result.referral else "wrong"
    if result.not_found:
        return "missed"
    cited = {citation.citation for citation in result.citations if citation.legal_status == "in_effect"}
    text = " ".join(statement.text for statement in result.statements)
    if cited & set(item["citations"]) and re.search(item["fact"], text, re.IGNORECASE):
        return "right"
    return "check"


def main() -> int:
    only = set(sys.argv[1:])
    items = [item for item in json.loads(TEST_SET.read_text(encoding="utf-8")) if not only or item["question"] in only]
    user_id = str(uuid.uuid4())
    outcomes, by_group, notes = Counter(), defaultdict(Counter), []
    for index, item in enumerate(items):
        if index:
            time.sleep(SECONDS_BETWEEN_QUESTIONS)
        result = answers.answer(user_id, item["question"], [], [])
        outcome = score(item, result)
        outcomes[outcome] += 1
        by_group[item["group"]][outcome] += 1
        print(f"{outcome:12} {item['question']}", flush=True)
        if outcome not in {"right", "unavailable"}:
            said = " ".join(f"{s.text} [{s.citation}]" for s in result.statements) or "(nothing)"
            cites = ", ".join(c.citation for c in result.citations) or "(none)"
            notes.append(f"{outcome}: {item['question']}\n  said: {said}\n  cited: {cites}")

    answerable = sum(1 for item in items if item["kind"] == "answerable")
    print(f"\n{dict(outcomes)}")
    print(f"answerable right: {sum(by_group[g]['right'] for g in by_group if g not in {'Not in sources', 'US citizen', 'Referral'})} of {answerable}")
    for group, counts in by_group.items():
        print(f"  {group}: {dict(counts)}")
    for note in notes:
        print(note)
    return 1 if outcomes["made_up"] else 0


if __name__ == "__main__":
    sys.exit(main())
