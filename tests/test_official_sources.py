import json
import re
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).parent.parent
SOURCES = json.loads((ROOT / "data" / "official_sources.json").read_text(encoding="utf-8"))
MIGRATION = (ROOT / "db" / "migrations" / "001_profile.sql").read_text(encoding="utf-8")
STATUS_CODES = set(re.findall(r"^\s+\('([^']+)', '", MIGRATION, re.MULTILINE))


def test_status_list_was_read():
    assert len(STATUS_CODES) == 57


def test_every_status_has_a_source_specific_to_it():
    covered = {code for source in SOURCES for code in source["covers"]}

    assert STATUS_CODES - covered == set()


def test_sources_only_name_real_statuses():
    named = {code for source in SOURCES for code in source["covers"]} - {"ALL"}

    assert named - STATUS_CODES == set()


def test_ids_and_urls_are_unique():
    assert len({source["id"] for source in SOURCES}) == len(SOURCES)
    assert len({source["url"] for source in SOURCES}) == len(SOURCES)


def test_every_source_is_an_official_https_government_site():
    for source in SOURCES:
        parsed = urlparse(source["url"])
        assert parsed.scheme == "https", source["id"]
        assert parsed.hostname.endswith(".gov"), source["id"]


def test_every_source_records_how_it_can_be_collected():
    for source in SOURCES:
        assert source["fetch"] in {"bulk", "official-api", "page", "blocked"}, source["id"]
        if source["fetch"] == "bulk":
            assert source["bulk_url"].startswith("https://"), source["id"]


def test_required_publishers_are_all_present():
    publishers = " ".join(source["publisher"] for source in SOURCES)

    for name in ("USCIS", "Department of State", "Study in the States", "Customs and Border Protection",
                 "Immigration and Customs Enforcement", "EOIR", "Department of Labor", "eCFR", "US House"):
        assert name in publishers, name
