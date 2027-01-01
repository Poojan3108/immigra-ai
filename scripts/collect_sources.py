"""Collects official bulk sources into source_documents, then updates the rule tracker through the watcher.
Run: python -m scripts.collect_sources

Codified law is labeled in_effect, which doesn't show a court block. The rule tracker adds that (R1.3):
the eCFR prints a rule's text on its effective date even when a court has postponed it.
Federal Register documents are labeled proposed or final_not_effective.
"""
import io
import re
import sys
import time
import zipfile
from datetime import UTC, date, datetime

import httpx

from app import federal_register, watch
from app.db import admin_connection
from app.federal_register import HEADERS
from app.federal_register import get_politely as _get_politely
from app.source_library import Section, federal_register_status, parse_ecfr, parse_federal_register, parse_usc

ECFR = "https://www.govinfo.gov/bulkdata/ECFR/title-{0}/ECFR-title{0}.xml"
ECFR_TITLES = {
    8: {"*": "cfr-8"},
    20: {"655": "cfr-20-655"},
    22: {"41": "cfr-22-41", "42": "cfr-22-42", "62": "cfr-22-62"},
}
USC_PAGE = "https://uscode.house.gov/download.html"
USC_LINK = re.compile(r'href="(download/releasepoints/[^"]*xml_usc08[^"]*\.zip)"')
USC_DATE = re.compile(r"Public Law [\d-]+ \((\w+ \d+, \d{4})\)")

# The Government Publishing Office's official copy of each Federal Register document.
GOVINFO_FR_TEXT = "https://www.govinfo.gov/content/pkg/FR-{0}/html/{1}.htm"
SECONDS_BETWEEN_DOCUMENTS = 3

# An EOIR copy is a duplicate when the DHS section it mirrors exists with the same title.
MARK_DUPLICATES = r"""
update public.source_documents copy
set duplicate_of = original.citation
from public.source_documents original
where copy.source_id = 'cfr-8'
  and copy.citation ~ '^8 CFR 1\d{3}\.'
  and original.citation = regexp_replace(copy.citation, '^8 CFR 1(\d{3})', '8 CFR \1')
  and lower(original.title) = lower(copy.title)
"""

UPSERT = """
insert into public.source_documents
    (source_id, citation, title, url, body, content_hash, legal_status, source_as_of, retrieved_at)
values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
on conflict (source_id, citation) do update set
    title = excluded.title, url = excluded.url, body = excluded.body,
    content_hash = excluded.content_hash, legal_status = excluded.legal_status,
    source_as_of = excluded.source_as_of, retrieved_at = excluded.retrieved_at
"""


def collect_usc(client: httpx.Client) -> list[Section]:
    page = client.get(USC_PAGE)
    page.raise_for_status()
    link = USC_LINK.search(page.text)
    if link is None:
        raise RuntimeError("The US Code download link wasn't found")
    released = USC_DATE.search(page.text)
    as_of = datetime.strptime(released[1], "%B %d, %Y").date() if released else None
    download = client.get(f"https://uscode.house.gov/{link[1]}")
    download.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
        return list(parse_usc(archive.read("usc08.xml"), "ina", as_of))


def _save(sections: list[Section], replace_source: str | None = None) -> None:
    retrieved_at = datetime.now(UTC)
    rows = [
        (s.source_id, s.citation, s.title, s.url, s.body, s.content_hash, s.legal_status, s.source_as_of, retrieved_at)
        for s in sections
    ]
    with admin_connection() as connection, connection.cursor() as cursor:
        if replace_source:
            cursor.execute("delete from public.source_documents where source_id = %s", (replace_source,))
        cursor.executemany(UPSERT, rows)
    print(f"saved {len(rows)} sections", flush=True)


def collect_federal_register(client: httpx.Client, today: date, documents: list[dict]) -> list[Section]:
    """Pending documents affecting the immigration regulations, labeled so they can't pass as law."""
    found: dict[str, Section] = {}
    rins: dict[str, list[str]] = {}
    # A proposal is out of date once a final rule with the same regulation number exists, even one in effect.
    finalized = {rin for d in documents if d["type"] == "Rule" for rin in d.get("regulation_id_numbers") or []}
    for document in documents:
        if federal_register_status(document["type"], document.get("effective_on"), today) is None:
            continue
        if document["citation"] in found:
            continue
        time.sleep(SECONDS_BETWEEN_DOCUMENTS)
        text_url = GOVINFO_FR_TEXT.format(document["publication_date"], document["document_number"])
        section = parse_federal_register(document, _get_politely(client, text_url).text, today)
        if section:
            found[section.citation] = section
            rins[section.citation] = document.get("regulation_id_numbers") or []
    return [
        section for section in found.values()
        if not (section.legal_status == "proposed" and set(rins[section.citation]) & finalized)
    ]


def main() -> int:
    sections: list[Section] = []
    with httpx.Client(headers=HEADERS, timeout=180, follow_redirects=True) as client:
        for title_number, part_sources in ECFR_TITLES.items():
            response = client.get(ECFR.format(title_number))
            response.raise_for_status()
            found = list(parse_ecfr(response.content, title_number, part_sources))
            print(f"title {title_number} CFR: {len(found)} sections", flush=True)
            sections.extend(found)
        found = collect_usc(client)
        print(f"8 U.S.C.: {len(found)} sections", flush=True)
        sections.extend(found)
        # Saved first, so a problem with the slower step below can't hold up the law.
        _save(sections)
        with admin_connection() as connection:
            marked = connection.execute(MARK_DUPLICATES).rowcount
        print(f"marked {marked} duplicate EOIR sections", flush=True)

        today = datetime.now(UTC).date()
        documents = federal_register.documents(client, today)
        found = collect_federal_register(client, today, documents)
        print(f"Federal Register: {len(found)} pending documents", flush=True)
        # Replaced whole, so a rule that has taken effect can't stay labeled as pending.
        _save(found, replace_source="federal-register")
    # The tracker is refreshed through the watcher, so any stage change or new document since its last run is
    # stored as a change for review. Saving the tracker directly would make those changes look already known.
    summary = watch.run(fetch=lambda _today: documents)
    if summary.ok:
        print(f"rule tracker updated: {summary.changes_saved} new changes for review", flush=True)
    else:
        print(f"rule tracker not updated: {summary.error_type}", flush=True)
    return 0 if summary.ok else 1


if __name__ == "__main__":
    sys.exit(main())
