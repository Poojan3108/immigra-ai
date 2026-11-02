from pathlib import Path

import pytest

from app import ai, document_reader, uploads
from app.document_fields import ValueType, allowed_fields

SAMPLES = Path(__file__).parent / "samples"


def _checked(name: str) -> uploads.CheckedDocument:
    return uploads.check_upload((SAMPLES / name).read_bytes())


def _reply(monkeypatch, *replies):
    calls = []
    queue = list(replies)

    def fake(prompt, jpegs):
        calls.append((prompt, jpegs))
        return queue.pop(0)

    monkeypatch.setattr(ai, "vision_json", fake)
    return calls


@pytest.mark.parametrize(
    ("value", "value_type", "expected"),
    [
        ("2031-02-03", ValueType.DATE, "2031-02-03"),
        ("2031-02-30", ValueType.DATE, None),
        ("02/03/2031", ValueType.DATE, None),
        ("soon", ValueType.DATE, None),
        ("D/S", ValueType.DATE, None),
        ("D/S", ValueType.DATE_OR_TEXT, "D/S"),
        ("2029-09-30", ValueType.DATE_OR_TEXT, "2029-09-30"),
        ("  H-1B ", ValueType.TEXT, "H-1B"),
        ("C03B", ValueType.TEXT, "C03B"),
        ("I-129", ValueType.TEXT, "I-129"),
        ("Master's", ValueType.TEXT, "Master's"),
        ("null", ValueType.TEXT, None),
        ("N/A", ValueType.TEXT, None),
        ("", ValueType.TEXT, None),
        (None, ValueType.TEXT, None),
        (20310203, ValueType.DATE, None),
        (["2031-02-03"], ValueType.DATE, None),
        ("x" * 121, ValueType.TEXT, None),
    ],
)
def test_values_are_checked(value, value_type, expected):
    assert document_reader.clean_value(value, value_type) == expected


@pytest.mark.parametrize(
    "identifier",
    ["N0012345678", "A123456789", "EAC2190012345", "X0000002", "000-000-001", "person@example.com"],
)
def test_identity_values_are_dropped_from_any_field(identifier):
    assert document_reader.clean_value(identifier, ValueType.TEXT) is None


def test_every_allowed_field_is_returned_and_others_are_dropped(monkeypatch):
    _reply(monkeypatch, {"passport_expiry": "2031-02-03", "passport_number": "X0000002", "name": "SAMPLE"})

    result = document_reader.extract_fields(_checked("passport_day_first.pdf"), "Passport")

    assert set(result) == set(allowed_fields("Passport"))
    assert result["passport_expiry"] == "2031-02-03"
    assert result["passport_issue_date"] is None
    assert "X0000002" not in result.values()


def test_known_type_is_not_left_to_the_model(monkeypatch):
    _reply(monkeypatch, {"document_type": "Something else"})

    assert document_reader.extract_fields(_checked("ead.pdf"), "EAD")["document_type"] == "EAD"


def test_all_pages_are_sent_and_results_merged(monkeypatch):
    calls = _reply(monkeypatch, {"i20_school": "Sample State University", "i20_opt_end": "2028-05-31"})

    result = document_reader.extract_fields(_checked("i20_opt.pdf"), "I-20")

    assert len(calls[0][1]) == 2
    assert result["i20_school"] == "Sample State University"
    assert result["i20_opt_end"] == "2028-05-31"


def test_long_documents_are_split_into_batches_and_first_value_wins(monkeypatch):
    pages = [b"jpeg"] * 7
    monkeypatch.setattr(document_reader, "page_jpegs", lambda document: pages)
    calls = _reply(
        monkeypatch,
        {"i20_school": "First"},
        {"i20_school": "Second", "i20_major": "Biology"},
        {},
    )

    result = document_reader.extract_fields(_checked("i20_opt.pdf"), "I-20")

    assert [len(call[1]) for call in calls] == [3, 3, 1]
    assert result["i20_school"] == "First"
    assert result["i20_major"] == "Biology"


def test_a_failed_page_fails_the_whole_read(monkeypatch):
    monkeypatch.setattr(document_reader, "page_jpegs", lambda document: [b"jpeg"] * 4)
    answers = iter([{"i20_school": "First"}])

    def fake(prompt, jpegs):
        try:
            return next(answers)
        except StopIteration:
            raise ai.AIUnavailable from None

    monkeypatch.setattr(ai, "vision_json", fake)

    with pytest.raises(ai.AIUnavailable):
        document_reader.extract_fields(_checked("i20_opt.pdf"), "I-20")


def test_prompt_asks_only_for_allowed_fields_and_forbids_guessing(monkeypatch):
    calls = _reply(monkeypatch, {})

    document_reader.extract_fields(_checked("visa.pdf"), "Visa")

    prompt = calls[0][0]
    assert "visa_expiry" in prompt
    assert "passport_expiry" not in prompt
    assert "Never guess" in prompt
