"""Turns official bulk files into citable sections. Each section keeps its exact citation and link."""
import hashlib
import html
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime

# Editorial history and notes aren't the rule itself, so they aren't part of the citable text.
_ECFR_SKIPPED_TAGS = {"HEAD", "CITA", "EDNOTE", "SECAUTH"}
_USC_SKIPPED_TAGS = {"num", "heading", "notes", "note", "sourceCredit"}
_USC_NOT_IN_FORCE = {"repealed", "transferred", "omitted", "renumbered", "reserved"}


@dataclass
class Section:
    source_id: str
    citation: str
    title: str
    url: str
    body: str
    source_as_of: date | None
    legal_status: str = "in_effect"

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(f"{self.title}\n{self.body}".encode()).hexdigest()


def _local_name(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def _text_without(element: ET.Element, skipped: set[str]) -> str:
    parts = [element.text or ""]
    for child in element:
        if _local_name(child) not in skipped:
            parts.append(_text_without(child, skipped))
        parts.append(child.tail or "")
    return "".join(parts)


def _normalize(text: str) -> str:
    # Published files occasionally hold stray NUL characters, which Postgres can't store.
    return re.sub(r"\s+", " ", text.replace("\x00", "")).strip()


def _ecfr_as_of(root: ET.Element) -> date | None:
    for element in root.iter("AMDDATE"):
        # Months appear as "Oct.", "Sept." or "May".
        match = re.fullmatch(r"([A-Za-z]{3})[a-z]*\.? (\d{1,2}), (\d{4})", _normalize(element.text or ""))
        if match is None:
            return None
        return datetime.strptime(" ".join(match.groups()), "%b %d %Y").date()
    return None


def parse_ecfr(xml: bytes, title_number: int, part_sources: dict[str, str]) -> Iterator[Section]:
    """part_sources maps a part number to its source id, with "*" covering every other part."""
    root = ET.fromstring(xml)
    as_of = _ecfr_as_of(root)
    for part in root.iter("DIV5"):
        source_id = part_sources.get(part.get("N", ""), part_sources.get("*"))
        if source_id is None:
            continue
        for section in part.iter("DIV8"):
            number = section.get("N", "").replace("§", "").strip()
            body = _normalize(_text_without(section, _ECFR_SKIPPED_TAGS))
            if not number or not body:
                continue
            head = _normalize(section.findtext("HEAD") or "")
            yield Section(
                source_id=source_id,
                citation=f"{title_number} CFR {number}",
                title=re.sub(r"^§+\s*[\w.\-–, ]*?\d\S*\s+", "", head) or head,
                url=f"https://www.ecfr.gov/current/title-{title_number}/section-{number}",
                body=body,
                source_as_of=as_of,
            )


def federal_register_status(document_type: str, effective_on: str | None, today: date) -> str | None:
    """Returns a label for a pending document, or None when it has nothing pending to add.

    A final rule already in effect is left out, because it's in the codified regulations. Those
    are the text to cite, and a label here couldn't show whether a court has since blocked it.
    """
    if document_type == "Proposed Rule":
        return "proposed"
    if document_type == "Rule" and effective_on and date.fromisoformat(effective_on) > today:
        return "final_not_effective"
    return None


def parse_federal_register(document: dict, raw_text: str, today: date) -> Section | None:
    status = federal_register_status(document["type"], document.get("effective_on"), today)
    body = _normalize(html.unescape(re.sub(r"<[^>]+>", " ", raw_text)))
    if status is None or not body:
        return None
    return Section(
        source_id="federal-register",
        citation=document["citation"],
        title=_normalize(document["title"]),
        url=document["html_url"],
        body=body,
        source_as_of=date.fromisoformat(document["publication_date"]),
        legal_status=status,
    )


def _usc_sections(element: ET.Element) -> Iterator[ET.Element]:
    for child in element:
        name = _local_name(child)
        if name in {"note", "notes", "quotedContent"}:
            continue
        if name == "section" and (child.get("identifier") or "").startswith("/us/usc/"):
            yield child
        else:
            yield from _usc_sections(child)


def parse_usc(xml: bytes, source_id: str, as_of: date | None) -> Iterator[Section]:
    root = ET.fromstring(xml)
    for section in _usc_sections(root):
        if section.get("status") in _USC_NOT_IN_FORCE:
            continue
        match = re.fullmatch(r"/us/usc/t(\d+)/s([^/]+)", section.get("identifier", ""))
        heading = next((child for child in section if _local_name(child) == "heading"), None)
        body = _normalize(_text_without(section, _USC_SKIPPED_TAGS))
        if match is None or not body:
            continue
        title_number, number = match.groups()
        yield Section(
            source_id=source_id,
            citation=f"{title_number} U.S.C. {number}",
            title=_normalize("".join(heading.itertext())) if heading is not None else "",
            url=f"https://uscode.house.gov/us/usc/t{title_number}/s{number}/",
            body=body,
            source_as_of=as_of,
        )
