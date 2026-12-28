from datetime import date

import httpx
import psycopg
import pytest

from app.db import admin_connection, user_transaction
from app.source_library import federal_register_status, parse_ecfr, parse_federal_register, parse_usc

ECFR = b"""<DLPSTEXTCLASS><HEADER><AMDDATE>Oct. 14, 2026
</AMDDATE></HEADER><TEXT>
<DIV5 N="214" TYPE="PART"><HEAD>PART 214</HEAD>
<DIV8 N="&#167; 214.15" TYPE="SECTION"><HEAD>&#167; 214.15   Certain spouses.</HEAD>
<P>(a) <I>Aliens abroad.</I> Rule text.</P>
<CITA>[65 FR 1, Jan. 1, 2000]</CITA></DIV8>
<DIV8 N="&#167; 214.16" TYPE="SECTION"><HEAD>&#167; 214.16   [Reserved]</HEAD></DIV8>
</DIV5>
<DIV5 N="99" TYPE="PART"><DIV8 N="&#167; 99.1" TYPE="SECTION"><HEAD>&#167; 99.1 Other.</HEAD><P>Other part.</P></DIV8></DIV5>
</TEXT></DLPSTEXTCLASS>"""

USC = b"""<uscDoc xmlns="http://xml.house.gov/schemas/uslm/1.0"><main><title><chapter>
<section identifier="/us/usc/t8/s1101"><num>&#167; 1101.</num><heading> Definitions</heading>
<subsection><num>(a)</num><content>Statute text.</content></subsection>
<sourceCredit>(June 27, 1952)</sourceCredit>
<notes><note><p>Editorial note. <quotedContent><section identifier="/us/usc/t8/s9999"><content>Quoted.</content></section></quotedContent></p></note></notes>
</section>
<section identifier="/us/usc/t8/s1102" status="repealed"><content>Gone.</content></section>
<section identifier="/us/usc/t8/s1103/note"><content>Not a real section.</content></section>
</chapter></title></main></uscDoc>"""


def test_ecfr_sections_keep_citation_link_and_rule_text_only():
    sections = list(parse_ecfr(ECFR, 8, {"214": "cfr-8"}))

    assert len(sections) == 1
    section = sections[0]
    assert section.source_id == "cfr-8"
    assert section.citation == "8 CFR 214.15"
    assert section.title == "Certain spouses."
    assert section.url == "https://www.ecfr.gov/current/title-8/section-214.15"
    assert section.body == "(a) Aliens abroad. Rule text."
    assert section.source_as_of == date(2026, 10, 14)


@pytest.mark.parametrize(
    ("printed", "expected"),
    [(b"Oct. 14, 2026", date(2026, 10, 14)), (b"Sept. 3, 2026", date(2026, 9, 3)), (b"May 1, 2026", date(2026, 5, 1))],
)
def test_ecfr_as_of_date_formats(printed, expected):
    xml = ECFR.replace(b"Oct. 14, 2026", printed)

    assert next(parse_ecfr(xml, 8, {"214": "cfr-8"})).source_as_of == expected


def test_ecfr_wildcard_covers_other_parts():
    assert {s.source_id for s in parse_ecfr(ECFR, 8, {"214": "first", "*": "rest"})} == {"first", "rest"}


def test_usc_keeps_statute_text_and_drops_notes_and_repealed_sections():
    sections = list(parse_usc(USC, "ina", date(2026, 10, 22)))

    assert [section.citation for section in sections] == ["8 U.S.C. 1101"]
    section = sections[0]
    assert section.title == "Definitions"
    assert section.body == "Statute text."
    assert section.url == "https://uscode.house.gov/us/usc/t8/s1101/"


TODAY = date(2026, 11, 2)
FR_DOCUMENT = {
    "type": "Proposed Rule",
    "citation": "91 FR 1234",
    "title": " A rule ",
    "html_url": "https://www.federalregister.gov/documents/x",
    "effective_on": None,
    "publication_date": "2026-10-01",
}


@pytest.mark.parametrize(
    ("document_type", "effective_on", "expected"),
    [
        ("Proposed Rule", None, "proposed"),
        ("Rule", "2026-12-01", "final_not_effective"),
        ("Rule", "2026-11-02", None),
        ("Rule", "2026-01-01", None),
        ("Rule", None, None),
        ("Notice", "2026-12-01", None),
    ],
)
def test_federal_register_labels_never_pass_pending_rules_as_law(document_type, effective_on, expected):
    assert federal_register_status(document_type, effective_on, TODAY) == expected


def test_federal_register_document_keeps_its_label_and_clean_text():
    section = parse_federal_register(FR_DOCUMENT, "<html><pre>Rule &amp; text\n here</pre></html>", TODAY)

    assert section.legal_status == "proposed"
    assert section.citation == "91 FR 1234"
    assert section.title == "A rule"
    assert section.body == "Rule & text here"
    assert section.source_as_of == date(2026, 10, 1)


def test_stray_nul_characters_are_removed():
    section = parse_federal_register(FR_DOCUMENT, "Rule\x00 text", TODAY)

    assert section.body == "Rule text"


def test_same_text_has_the_same_hash_and_changes_are_detected():
    first = next(parse_ecfr(ECFR, 8, {"214": "cfr-8"}))
    second = next(parse_ecfr(ECFR.replace(b"Rule text", b"New text"), 8, {"214": "cfr-8"}))

    assert first.content_hash == next(parse_ecfr(ECFR, 8, {"214": "cfr-8"})).content_hash
    assert first.content_hash != second.content_hash


@pytest.mark.integration
@pytest.mark.parametrize(
    ("citation", "source_id", "phrase"),
    [
        ("8 CFR 214.2", "cfr-8", "nonimmigrant"),
        ("8 CFR 214.15", "cfr-8", "V nonimmigrant"),
        ("8 CFR 274a.12", "cfr-8", "employment"),
        ("22 CFR 41.31", "cfr-22-41", "visitor"),
        ("22 CFR 62.1", "cfr-22-62", "exchange"),
        ("20 CFR 655.700", "cfr-20-655", "H-1B"),
        ("8 U.S.C. 1101", "ina", "alien"),
        ("8 U.S.C. 1254a", "ina", "protected status"),
    ],
)
def test_collected_law_is_present_with_its_text(citation, source_id, phrase):
    with admin_connection() as connection:
        row = connection.execute(
            "select source_id, body, url, legal_status from public.source_documents where citation = %s", (citation,)
        ).fetchone()

    assert row is not None, citation
    assert row[0] == source_id
    assert phrase.lower() in row[1].lower()
    assert row[2].startswith("https://")
    assert row[3] == "in_effect"


@pytest.mark.integration
def test_collected_federal_register_documents_are_only_ever_pending():
    with admin_connection() as connection:
        labels = connection.execute(
            "select distinct legal_status from public.source_documents where source_id = 'federal-register'"
        ).fetchall()

    assert labels
    assert {label[0] for label in labels} <= {"proposed", "final_not_effective"}


@pytest.mark.integration
def test_stored_us_code_links_open_the_cited_section():
    with admin_connection() as connection:
        rows = connection.execute(
            "select url, title from public.source_documents where citation in ('8 U.S.C. 1101', '8 U.S.C. 1254a')"
        ).fetchall()

    assert len(rows) == 2
    for url, title in rows:
        response = httpx.get(url, timeout=40, follow_redirects=True)
        assert response.status_code == 200, url
        assert title.split()[0].lower() in response.text.lower()


@pytest.mark.integration
def test_signed_in_users_can_read_sources_but_not_change_them():
    user_id = str(__import__("uuid").uuid4())
    with user_transaction(user_id) as connection:
        count = connection.execute("select count(*) from public.source_documents").fetchone()[0]
    assert count > 1000

    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with user_transaction(user_id) as connection:
            connection.execute("delete from public.source_documents")

    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with admin_connection() as connection:
            connection.execute("set local role anon")
            connection.execute("select * from public.source_documents")
