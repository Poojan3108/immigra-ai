import re

from app.document_fields import CORE_FIELDS, DOCUMENT_FIELDS, ValueType, allowed_fields, field_label

FORBIDDEN = re.compile(
    r"sevis|number|_no$|_id$|a_num|receipt|uscis_|name|birth|dob|address|signature_name|barcode|annotation",
    re.IGNORECASE,
)


def _all_keys() -> list[str]:
    keys = list(CORE_FIELDS)
    for fields in DOCUMENT_FIELDS.values():
        keys.extend(fields)
    return keys


def test_no_identity_or_personal_fields_are_allowed():
    assert [key for key in _all_keys() if FORBIDDEN.search(key)] == []


def test_field_keys_are_unique_across_documents():
    keys = _all_keys()

    assert len(keys) == len(set(keys))


def test_unknown_document_type_gets_core_fields_only():
    assert allowed_fields("Refugee travel document") == CORE_FIELDS


def test_known_document_gets_core_and_detailed_fields():
    fields = allowed_fields("Passport")

    assert fields["passport_expiry"] is ValueType.DATE
    assert "status_or_class" in fields
    assert "visa_expiry" not in fields


def test_known_document_has_no_duplicate_generic_dates():
    assert not {"issue_date", "valid_from", "valid_until"} & set(allowed_fields("Passport"))


def test_labels_on_one_document_are_unique():
    for document_type in DOCUMENT_FIELDS:
        labels = [field_label(key) for key in allowed_fields(document_type)]
        assert len(labels) == len(set(labels)), document_type


def test_i94_admit_until_can_hold_duration_of_status():
    assert allowed_fields("I-94")["i94_admit_until"] is ValueType.DATE_OR_TEXT
