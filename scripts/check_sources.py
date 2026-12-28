"""Confirms each official source still opens. Run: python -m scripts.check_sources

Prints anything needing a look. A 403 means the site refused this script, not that the page is gone.
"""
import json
import sys
from pathlib import Path

import httpx

SOURCES = Path(__file__).parent.parent / "data" / "official_sources.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130 Safari/537.36"}


def main() -> int:
    problems = 0
    sources = json.loads(SOURCES.read_text(encoding="utf-8"))
    with httpx.Client(headers=HEADERS, timeout=30, follow_redirects=True) as client:
        for source in sources:
            try:
                response = client.get(source["url"])
                status, final = response.status_code, str(response.url)
            except httpx.HTTPError as error:
                status, final = type(error).__name__, ""
            moved = final and final.rstrip("/").lower() != source["url"].rstrip("/").lower()
            if status != 200 or moved:
                problems += 1
                print(f"{status} {source['id']} {source['url']}" + (f" -> {final}" if moved else ""), flush=True)
    print(f"{len(sources)} checked, {problems} to look at")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
