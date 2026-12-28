"""Measures how often search finds the expected law. Run: python -m scripts.measure_search"""
import json
import sys
import uuid
from collections import Counter
from pathlib import Path

from app.search import search

TESTS = Path(__file__).parent.parent / "tests"


def load_questions() -> list[dict]:
    """The search questions plus the answerable Q&A questions, each asked once."""
    items = json.loads((TESTS / "retrieval_questions.json").read_text(encoding="utf-8"))
    items += [item for item in json.loads((TESTS / "qa_test_set.json").read_text(encoding="utf-8")) if item["kind"] == "answerable"]
    unique = {}
    for item in items:
        unique.setdefault(item["question"], item)
    return list(unique.values())


def main() -> int:
    # Answers use the top 6, so that's the default. Pass a number to measure another cut-off.
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 6
    user_id = str(uuid.uuid4())
    questions = load_questions()
    found, totals, misses = Counter(), Counter(), []
    for item in questions:
        results = search(user_id, item["question"], limit=limit)
        citations = [result.citation for result in results]
        totals[item["group"]] += 1
        if set(citations) & set(item["citations"]):
            found[item["group"]] += 1
        else:
            misses.append((item["question"], item["citations"], citations))
    print(f"found the expected law in the top {limit} for {sum(found.values())} of {len(questions)} questions")
    for group in totals:
        print(f"  {group}: {found[group]}/{totals[group]}")
    for question, expected, citations in misses:
        print(f"MISS: {question}\n  expected {expected}\n  got {citations}")
    return 1 if misses else 0


if __name__ == "__main__":
    sys.exit(main())
