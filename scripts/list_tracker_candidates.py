"""Lists documents a person should read before adding them to data/tracked_actions.json. Adds nothing itself.
Run: python -m scripts.list_tracker_candidates [--courts N]

- Tracked rules whose stage is unclear, with the reason.
- Presidential documents on immigration from the Federal Register, which may be actions in effect or
  announcements. Those with immigration words in the title come first, and --all shows the rest.
- Court opinions on govinfo that name a tracked final rule's title. govinfo publishes opinions late and
  doesn't say whether one was later stayed on appeal, so finding none doesn't mean there is no order.
"""
import argparse
import re
import sys
import time
from datetime import UTC, datetime, timedelta

import httpx

from app import rule_tracker
from app.config import settings
from app.db import admin_connection
from app.federal_register import API as FEDERAL_REGISTER_API
from app.federal_register import DAYS as FEDERAL_REGISTER_DAYS
from app.federal_register import HEADERS
from app.federal_register import get_politely as _get_politely

GOVINFO_SEARCH = "https://api.govinfo.gov/search"
PRESIDENTIAL_TERMS = "nonimmigrant | visa | visas | immigration | refugee | asylum"
# The shared test key allows only a few searches an hour.
SECONDS_BETWEEN_SEARCHES = 4
TITLE_WORDS = 8
# Full-text search also returns proclamations like Labor Day, so titles that look related are listed first.
_IMMIGRATION_TITLE = re.compile(
    r"immigra|visa|entry|refugee|asylum|alien|nonimmigrant|citizenship|border|invasion|deferred enforced departure|"
    r"gold card|birth tourism|foreign (nationals|workers|terrorists)",
    re.IGNORECASE,
)


def _tracked() -> tuple[set[str], set[str]]:
    actions = rule_tracker.reviewed_actions()
    return {a["citation"] for a in actions}, {a["url"] for a in actions}


def presidential_documents(client: httpx.Client, since: str) -> list[dict]:
    params = {
        "conditions[type][]": "PRESDOCU",
        "conditions[term]": PRESIDENTIAL_TERMS,
        "conditions[publication_date][gte]": since,
        "fields[]": ["citation", "title", "subtype", "publication_date", "html_url"],
        "order": "newest",
        "per_page": 100,
    }
    results, url = [], FEDERAL_REGISTER_API
    while url:
        payload = _get_politely(client, url, params if url == FEDERAL_REGISTER_API else None).json()
        results.extend(payload.get("results", []))
        url = payload.get("next_page_url")
    return results


def title_phrase(title: str) -> str:
    """The start of a rule's title, which an opinion about the rule quotes. Long enough to be specific.

    A one-word label before a colon, as in "Visas: Visa Bond Pilot Program", is skipped: searching for "Visas"
    alone matches almost every immigration case."""
    parts = [part.replace('"', "").split() for part in re.split(r"[;:]", title)]
    words = next((part for part in parts if len(part) > 1), parts[0])
    return " ".join(words[:TITLE_WORDS])


def court_opinions(client: httpx.Client, key: str, phrase: str, since: str) -> list[dict]:
    response = client.post(f"{GOVINFO_SEARCH}?api_key={key}", json={
        "query": f'collection:USCOURTS AND "{phrase}" AND publishdate:range({since},)',
        "pageSize": 10, "offsetMark": "*", "sorts": [{"field": "publishdate", "sortOrder": "DESC"}],
    })
    response.raise_for_status()
    return response.json().get("results", [])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--courts", type=int, default=None, help="search for at most this many rules")
    parser.add_argument("--all", action="store_true", help="also list presidential documents whose titles don't look related")
    args = parser.parse_args()
    today = datetime.now(UTC).date()
    since = (today - timedelta(days=FEDERAL_REGISTER_DAYS)).isoformat()
    citations, urls = _tracked()
    with admin_connection() as connection:
        rules = rule_tracker.read(connection)

    print("== Rules whose stage is unclear ==")
    for rule in rules:
        stage = rule.stage(today)
        if stage.name == rule_tracker.UNCLEAR:
            print(f"- {rule.id}: {rule.title}\n  {stage.note}")

    with httpx.Client(headers=HEADERS, timeout=60, follow_redirects=True) as client:
        print("\n== Presidential documents not yet reviewed ==")
        unreviewed = [d for d in presidential_documents(client, since) if d["citation"] not in citations]
        related = [d for d in unreviewed if _IMMIGRATION_TITLE.search(d["title"])]
        for document in unreviewed if args.all else related:
            print(f"- {document['publication_date']} {document['citation']} ({document.get('subtype')}): "
                  f"{document['title']}\n  {document['html_url']}")
        if not args.all and len(unreviewed) > len(related):
            print(f"({len(unreviewed) - len(related)} more matched the text but not the title. Show them with --all.)")

        key = settings.govinfo_api_key.get_secret_value() if settings.govinfo_api_key else "DEMO_KEY"
        searchable = [
            rule for rule in rules
            if rule.stage(today).name in (rule_tracker.IN_EFFECT, rule_tracker.FINAL_NOT_EFFECTIVE, rule_tracker.UNCLEAR,
                                          rule_tracker.BLOCKED)
        ]
        limit = args.courts if args.courts is not None else (len(searchable) if key != "DEMO_KEY" else 5)
        print(f"\n== Court opinions naming a tracked rule ({min(limit, len(searchable))} of {len(searchable)} rules searched) ==")
        if key == "DEMO_KEY":
            print("GOVINFO_API_KEY isn't set, so the shared test key is used and only a few rules are searched.")
        shown: set[tuple[str, str]] = set()
        for rule in searchable[:limit]:
            phrase = title_phrase(rule.title)
            published = min(d.published_on for d in rule.documents).isoformat()
            try:
                opinions = court_opinions(client, key, phrase, published)
            except httpx.HTTPStatusError as error:
                print(f"- stopped: govinfo answered {error.response.status_code}, most likely its rate limit")
                break
            for opinion in opinions:
                link = f"https://www.govinfo.gov/app/details/{opinion['packageId']}"
                if link not in urls and (rule.id, link) not in shown:
                    shown.add((rule.id, link))
                    print(f"- {rule.id} ({rule.title[:60]}): {opinion.get('dateIssued')} {opinion.get('title')}\n  {link}")
            time.sleep(SECONDS_BETWEEN_SEARCHES)
    return 0


if __name__ == "__main__":
    sys.exit(main())
