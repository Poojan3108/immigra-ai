"""Runs the rumor test set (R1.9) with the real model and reports accuracy per verdict.

Run in small batches, because each rumor uses about 2 Groq calls and the free tier allows little:
  python -m scripts.run_rumor_test_set --results <file> [case id ...]
Results are added to the file, so batches build one report. --report <file> prints it without running.
"""
import argparse
import json
import sys
import time
import uuid
from collections import Counter
from datetime import date
from pathlib import Path

from app import rule_tracker, rumors

TEST_SET = Path(__file__).parent.parent / "tests" / "rumor_test_set.json"
# Groq's current plan allows 8,000 tokens a minute, and one check can use most of that.
SECONDS_BETWEEN_CHECKS = 65


def cases() -> list[dict]:
    return json.loads(TEST_SET.read_text(encoding="utf-8"))["cases"]


def _key(item: dict) -> tuple[str, str | None]:
    return item["verdict"], item.get("reason")


def score(expected: list[dict], actual: list[dict]) -> list[tuple[dict, bool]]:
    """Pairs each expected claim with an unused actual claim of the same verdict (and reason, if given).
    Claim order and wording vary between runs, so claims are matched by result, not position."""
    unused = list(actual)
    scored = []
    for item in expected:
        # In a forward with several claims, "match" names a word the claim must hold, so a wrong verdict on
        # one claim can't fill the place of another claim's right one.
        claimed = [a for a in unused if not item.get("match") or item["match"].lower() in a.get("claim", "").lower()]
        if item.get("match") and not claimed:
            scored.append((item, False))
            continue
        match = next((a for a in claimed if a["verdict"] == item["verdict"]
                      and (item.get("reason") is None or a.get("reason") == item.get("reason"))), None)
        if match is None and item.get("match"):
            unused.remove(claimed[0])
        if match is not None:
            unused.remove(match)
        scored.append((item, match is not None))
    return scored


def reviewed(rule_id: str) -> bool:
    return any(a["rule"] == rule_id and a.get("checked_by") and a.get("checked_on") for a in rule_tracker.reviewed_actions())


def report(results: dict) -> None:
    per_verdict: dict[str, Counter] = {}
    by_id = {case["id"]: case for case in cases()}
    waiting = []
    for case_id, actual in results.items():
        case = by_id.get(case_id)
        if case is None:
            continue
        if case.get("needs_review") and not reviewed(case["needs_review"]):
            waiting.append(case_id)
            continue
        if actual is None:
            per_verdict.setdefault("unavailable", Counter())["missed"] += 1
            continue
        for item, hit in score(case["expected"], actual):
            label = item["verdict"] + (f" ({item['reason']})" if item.get("reason") else "")
            per_verdict.setdefault(label, Counter())["right" if hit else "missed"] += 1
            if not hit:
                print(f"MISS {case_id}: expected {label}, got {[_key(a) for a in actual]}")
    print("\nAccuracy per verdict:")
    for label, counts in sorted(per_verdict.items()):
        total = counts["right"] + counts["missed"]
        print(f"  {label}: {counts['right']} of {total}")
    print("  announced: no cases yet. They need a reviewed announcement in data/tracked_actions.json")
    if waiting:
        print(f"Waiting on review, not scored: {', '.join(waiting)}")
    missing = [case["id"] for case in cases() if case["id"] not in results]
    if missing:
        print(f"Not run yet: {', '.join(missing)}")


def run(selected: list[dict], results: dict, path: Path) -> None:
    user_id = str(uuid.uuid4())
    for count, case in enumerate(selected):
        if count:
            time.sleep(SECONDS_BETWEEN_CHECKS)
        result = rumors.check(user_id, case["text"], [], date.today())
        actual = None if result.unavailable else [
            {"verdict": c.verdict, "reason": c.reason, "claim": c.text,
             "evidence": [f"{e.relation} {e.citation} [{e.stage}]" for e in c.evidence]}
            for c in result.claims
        ]
        results[case["id"]] = actual
        path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"{case['id']}: {'UNAVAILABLE' if actual is None else [_key(a) for a in actual]}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, required=True, help="JSON file that collects results across batches")
    parser.add_argument("--report", action="store_true", help="print the report without running anything")
    parser.add_argument("ids", nargs="*", help="case ids to run; none runs every case not yet in the results")
    args = parser.parse_args()
    results = json.loads(args.results.read_text(encoding="utf-8")) if args.results.exists() else {}
    if not args.report:
        selected = [case for case in cases() if (case["id"] in args.ids) or (not args.ids and case["id"] not in results)]
        run(selected, results, args.results)
    report(results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
