"""Measures field extraction on the fake samples through the AI provider, and prints per-field accuracy.
Fake samples only. Run: python -m scripts.measure_extraction [file names to limit it to]

Groq's current plan allows 200,000 tokens a day and each file uses about 3,000, so a full run
uses about 90,000. Limit the run to the files you need.
"""
import json
import sys
import time
from collections import Counter
from pathlib import Path

from app import ai, document_reader, uploads

SAMPLES = Path(__file__).parent.parent / "tests" / "samples"
# Groq's current plan allows about 7,000 input tokens a minute, and an image uses about 2,500.
SECONDS_PER_PAGE = 25


def main() -> int:
    right, wrong_fields, leaks, unavailable = Counter(), [], [], []
    total = Counter()
    only = set(sys.argv[1:])
    for sample in json.loads((SAMPLES / "manifest.json").read_text(encoding="utf-8")):
        for name in sample["files"]:
            if only and name not in only:
                continue
            checked = uploads.check_upload((SAMPLES / name).read_bytes())
            time.sleep(SECONDS_PER_PAGE * checked.page_count)
            try:
                result = document_reader.extract_fields(checked, sample["type"])
            except ai.AIUnavailable:
                unavailable.append(name)
                print(f"unavailable: {name}", flush=True)
                continue
            expected_values = sample["first_page_expected"] if name.endswith(".png") else sample["expected"]
            for key, expected in expected_values.items():
                total[key] += 1
                if result.get(key) == expected:
                    right[key] += 1
                else:
                    wrong_fields.append((name, key, expected, result.get(key)))
            saved = " ".join(str(value) for value in result.values() if value)
            leaks.extend((name, value) for value in sample["must_not_save"] if value in saved)
            print(f"done: {name}", flush=True)

    print(f"\nfields right: {sum(right.values())} of {sum(total.values())}")
    print(f"unavailable files: {len(unavailable)} {unavailable}")
    print(f"private values kept: {len(leaks)} {leaks}")
    print("wrong:")
    for row in wrong_fields:
        print(" ", row)
    print("by field:")
    for key in sorted(total):
        print(f"  {key}: {right[key]}/{total[key]}")
    return 1 if wrong_fields or leaks or unavailable else 0


if __name__ == "__main__":
    sys.exit(main())
