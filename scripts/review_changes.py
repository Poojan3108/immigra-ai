"""Lists official changes waiting for review, and approves or rejects them (A1.9). Every change is
reviewed before any alert goes out (D27). The review steps are in docs/REVIEWING-ALERTS.md.

  python -m scripts.review_changes                      list pending changes with their explanations
  python -m scripts.review_changes approve <id> --by <name> [--statuses F-1,J-1]
  python -m scripts.review_changes reject <id> --by <name>
"""
import argparse
import sys

from app import alerts, rule_tracker
from app.db import admin_connection

_PENDING = """
select id, detected_on, kind, rule_title, citation, document_title, url, from_stage, to_stage, note, statuses, explanation,
    rule_id, source_text
from public.rule_changes where review_status = 'pending' order by detected_on, rule_title
"""
_DECIDE = """
update public.rule_changes set review_status = %s, reviewed_by = %s, reviewed_at = now(),
    statuses = coalesce(%s, statuses)
where id = %s and review_status = 'pending' and (%s = 'rejected' or explanation is not null)
"""


def _show(row, rules) -> str:
    change_id, detected, kind, rule, citation, title, url, before, after, note, statuses, explanation, rule_id, source = row
    stage = f"{before} -> {after}" if before and before != after else after
    lines = [f"{change_id}  {detected}  {kind}  {stage}", f"  {rule}", f"  {citation}: {title}", f"  {url}", f"  {note}"]
    # A1.11: deadline dates come from data/deadline_rules.json. Update it before approving if this changes them.
    for item in alerts.deadlines_resting_on(rule_id, citation, source, rules):
        lines.append(f"  tracked deadline that may change: {item}")
    if explanation is None:
        lines.append("  (not explained yet: run python -m scripts.watch_sources, or wait for the next run)")
        return "\n".join(lines)
    lines.append(f"  statuses: {', '.join(statuses) or 'none found, so only people who chose all changes would see it'}")
    for item in explanation.get("statuses", []):
        lines.append(f"    {item['code']}: \"{item['quote']}\"")
    for text in explanation.get("stage", []):
        lines.append(f"  stage: {text}")
    for heading in ("summary", "do", "dont"):
        for item in explanation.get(heading, []):
            lines.append(f"  {heading}: {item['text']}\n    quote: \"{item['quote']}\"")
    for text in explanation.get("stage_donts", []):
        lines.append(f"  dont (from the stage): {text}")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", nargs="?", choices=["approve", "reject"])
    parser.add_argument("change_id", nargs="?")
    parser.add_argument("--by", help="who reviewed it")
    parser.add_argument("--statuses", help="replace the statuses, comma separated codes from status_types")
    args = parser.parse_args()
    with admin_connection() as connection:
        if args.action is None:
            rows = connection.execute(_PENDING).fetchall()
            rules = rule_tracker.read(connection)
            for row in rows:
                print(_show(row, rules) + "\n")
            print(f"{len(rows)} waiting for review")
            return 0
        if not args.change_id or not args.by:
            parser.error("approve and reject need a change id and --by")
        statuses = None
        if args.statuses is not None:
            statuses = [code.strip().upper() for code in args.statuses.split(",") if code.strip()]
            known = {code for (code,) in connection.execute("select code from public.status_types").fetchall()}
            if unknown := [code for code in statuses if code not in known]:
                parser.error(f"unknown status codes: {', '.join(unknown)}")
        status = "approved" if args.action == "approve" else "rejected"
        updated = connection.execute(_DECIDE, (status, args.by, statuses, args.change_id, status)).rowcount
    print(status if updated else "no pending change with that id, or it has no explanation yet")
    return 0 if updated else 1


if __name__ == "__main__":
    sys.exit(main())
