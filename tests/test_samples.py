import json
import re
from datetime import date
from pathlib import Path

import pytest
from pypdf import PdfReader

from app.document_fields import ValueType, allowed_fields

SAMPLES = Path(__file__).parent / "samples"
MANIFEST = json.loads((SAMPLES / "manifest.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("sample", MANIFEST, ids=lambda sample: sample["id"])
def test_expected_values_fit_the_approved_field_list(sample):
    allowed = allowed_fields(sample["type"])

    for key, value in sample["expected"].items():
        assert key in allowed, key
        if allowed[key] is ValueType.DATE:
            date.fromisoformat(value)


@pytest.mark.parametrize("sample", MANIFEST, ids=lambda sample: sample["id"])
def test_every_file_exists_and_every_page_is_marked_as_a_specimen(sample):
    for name in sample["files"]:
        assert (SAMPLES / name).exists(), name

    reader = PdfReader(SAMPLES / f"{sample['id']}.pdf")
    assert len(reader.pages) == sample["page_count"]
    for page in reader.pages:
        assert "SPECIMEN" in page.extract_text()


@pytest.mark.parametrize("sample", MANIFEST, ids=lambda sample: sample["id"])
def test_fake_private_values_are_on_the_page_but_not_expected(sample):
    text = " ".join(page.extract_text() for page in PdfReader(SAMPLES / f"{sample['id']}.pdf").pages)

    assert sample["must_not_save"]
    for value in sample["must_not_save"]:
        assert value in text, value
        assert value not in sample["expected"].values(), value


def test_samples_cover_every_detailed_document_type_and_an_unknown_one():
    from app.document_fields import DOCUMENT_FIELDS

    types = {sample["type"] for sample in MANIFEST}

    assert set(DOCUMENT_FIELDS) <= types
    assert types - set(DOCUMENT_FIELDS)


def test_samples_cover_the_difficult_cases():
    by_id = {sample["id"]: sample for sample in MANIFEST}

    assert by_id["i94_duration_of_status"]["expected"]["i94_admit_until"] == "D/S"
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", by_id["i94_fixed_date"]["expected"]["i94_admit_until"])
    assert by_id["passport_day_first"]["expected"]["passport_expiry"] == "2031-02-03"
    assert by_id["i20_opt"]["page_count"] == 2
    assert "i20_opt_end" in by_id["i20_opt"]["expected"]
    assert "i20_opt_end" not in by_id["i20_opt"]["first_page_expected"]
