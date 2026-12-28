"""Updates only the rule tracker, from Federal Register details and data/tracked_actions.json.
Quick, because it fetches no rule text. Run: python -m scripts.update_rule_tracker"""
import sys
from collections import Counter
from datetime import UTC, datetime

import httpx

from app import federal_register, rule_tracker


def main() -> int:
    today = datetime.now(UTC).date()
    with httpx.Client(headers=federal_register.HEADERS, timeout=60, follow_redirects=True) as client:
        documents = federal_register.documents(client, today)
    print(f"Federal Register: {len(documents)} documents", flush=True)
    rules = rule_tracker.save(documents)
    print(f"rule tracker: {len(rules)} rules", flush=True)
    stages = Counter(rule.stage(today).name for rule in rules)
    print(", ".join(f"{name}: {count}" for name, count in sorted(stages.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
