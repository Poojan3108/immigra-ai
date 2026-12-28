"""Reads document details from the Federal Register's public API, the one official source that accepts
our requests. Used by the source collector, the rule tracker and the update watcher."""
import time
from datetime import date, timedelta

import httpx

HEADERS = {"User-Agent": "VisaAssistantSourceCollector/0.1"}
API = "https://www.federalregister.gov/api/v1/documents.json"
DAYS = 730
# Parts of the regulations whose rules the assistant covers.
CFR = [("8", None), ("22", "41"), ("22", "42"), ("22", "62"), ("20", "655")]
MAX_ATTEMPTS = 3
DEFAULT_RATE_LIMIT_WAIT_SECONDS = 120


def get_politely(client: httpx.Client, url: str, params: dict | None = None) -> httpx.Response:
    """Waits as long as the site asks when it says we're going too fast, then gives up."""
    for attempt in range(MAX_ATTEMPTS):
        response = client.get(url, params=params)
        if response.status_code != 429 or attempt == MAX_ATTEMPTS - 1:
            break
        wait = response.headers.get("retry-after", "")
        time.sleep(int(wait) if wait.isdigit() else DEFAULT_RATE_LIMIT_WAIT_SECONDS)
    response.raise_for_status()
    return response


def documents(client: httpx.Client, today: date) -> list[dict]:
    """Details of every proposed and final rule on the covered regulations in the window, once each.
    Only the details, not the text, so this is quick enough to run daily."""
    since = (today - timedelta(days=DAYS)).isoformat()
    found: dict[str, dict] = {}
    for title, part in CFR:
        params = {
            "conditions[cfr][title]": title,
            "conditions[type][]": ["PRORULE", "RULE"],
            "conditions[publication_date][gte]": since,
            "fields[]": [
                "title", "type", "citation", "html_url", "document_number", "effective_on", "publication_date",
                "regulation_id_numbers", "action", "abstract", "correction_of",
            ],
            "order": "newest",
            "per_page": 100,
        }
        if part:
            params["conditions[cfr][part]"] = part
        url: str | None = API
        while url:
            payload = get_politely(client, url, params if url == API else None).json()
            for document in payload.get("results", []):
                found.setdefault(document["document_number"], document)
            url = payload.get("next_page_url")
    return list(found.values())
