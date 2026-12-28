"""Explains a few stored Federal Register documents as if they were new changes, and prints the result.
Saves nothing. Uses one Groq call per document, spaced out for the free tier.

Run: python -m scripts.try_alerts ["91 FR 57807" ...]
"""
import sys
import time
from datetime import date

from app import alerts, rule_tracker
from app.db import admin_connection

DEFAULT = ["91 FR 57807", "91 FR 61940"]


def main() -> int:
    citations = sys.argv[1:] or DEFAULT
    today = date.today()
    with admin_connection() as connection:
        status_types = connection.execute("select code, name from public.status_types order by code").fetchall()
        rules = rule_tracker.read(connection)
        bodies = dict(connection.execute(
            "select citation, body from public.source_documents where source_id = 'federal-register' and citation = any(%s)",
            (citations,),
        ).fetchall())
    for index, citation in enumerate(citations):
        if index:
            time.sleep(65)
        rule = rule_tracker.for_citation(rules, citation)
        if rule is None or citation not in bodies:
            print(f"{citation}: not in the tracker or not stored\n")
            continue
        stage = rule.stage(today)
        found = alerts.explain(rule.title, citation, stage.name, rule_tracker.describe(stage),
                               alerts.excerpt(bodies[citation]), status_types)
        print(f"== {citation} {rule.title} ({stage.name})")
        print("statuses:", ", ".join(code for code, _ in found.statuses) or "none")
        for code, quote in found.statuses:
            print(f"  {code}: {quote}")
        for heading, items in (("summary", found.summary), ("do", found.do), ("dont", found.dont)):
            for point in items:
                print(f"{heading}: {point.text}\n  quote: {point.quote}")
        for text in found.stage + found.stage_donts:
            print(f"stage: {text}")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
