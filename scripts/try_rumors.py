"""Checks a few forwards with the real model and prints each claim's verdict and evidence.
Run: python -m scripts.try_rumors [index ...]   (about 2 Groq calls per forward)"""
import sys
import time
import uuid
from datetime import date

from app import rumors

# Groq's current plan allows 8,000 tokens a minute, and one check can use most of that.
SECONDS_BETWEEN_CHECKS = 65
FORWARDS = [
    "BREAKING: DHS wants to charge students a new fee to apply for OPT. Also F-1 grace period after graduation "
    "is now only 30 days not 60!! Forward to all your friends",
    "Bhai sun, H-1B walo ke liye naya rule: 60 days grace period khatam karne ka proposal aaya hai. "
    "Also USCIS is raising EB-5 fees. https://news.example.com/2026/09/h1b-grace-period-ending",
    "Starting today every green card holder must carry their card at all times or be deported immediately.",
]


def main(indexes: list[int]) -> None:
    user_id = str(uuid.uuid4())
    for count, index in enumerate(indexes):
        if count:
            time.sleep(SECONDS_BETWEEN_CHECKS)
        result = rumors.check(user_id, FORWARDS[index], [], date.today())
        print(f"\n=== {FORWARDS[index][:90]}")
        if result.unavailable:
            print("UNAVAILABLE")
        for claim in result.claims:
            print(f"- {claim.label} ({claim.reason}): {claim.text}\n  original: {claim.original}")
            for evidence in claim.evidence:
                print(f"    {evidence.relation} {evidence.citation} [{evidence.stage}]: {evidence.quote[:120]}")
        print(f"  other links: {result.other_links}, referral: {result.referral}, more: {result.too_many_claims}", flush=True)


if __name__ == "__main__":
    main([int(arg) for arg in sys.argv[1:]] or list(range(len(FORWARDS))))
