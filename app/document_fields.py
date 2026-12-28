"""The only fields that may be saved from a document (D18). Anything not listed here is discarded.

Never add names, birth dates, addresses or identity numbers. Q&A and deadlines don't need them.
"""
from enum import Enum


class ValueType(Enum):
    DATE = "date"
    TEXT = "text"
    # For example, an I-94 admit-until value is a date or "D/S".
    DATE_OR_TEXT = "date_or_text"


D, T, DT = ValueType.DATE, ValueType.TEXT, ValueType.DATE_OR_TEXT

# Captured from any immigration document, including types with no detailed list below.
CORE_FIELDS: dict[str, ValueType] = {
    "document_type": T,
    "status_or_class": T,
    "issue_date": D,
    "valid_from": D,
    "valid_until": DT,
}

DOCUMENT_FIELDS: dict[str, dict[str, ValueType]] = {
    "I-20": {
        "i20_school": T,
        "i20_program_level": T,
        "i20_major": T,
        "i20_program_start": D,
        "i20_program_end": D,
        "i20_travel_signature_date": D,
        "i20_opt_type": T,
        "i20_opt_start": D,
        "i20_opt_end": D,
    },
    "DS-2019": {
        "ds2019_program_sponsor": T,
        "ds2019_category": T,
        "ds2019_program_start": D,
        "ds2019_program_end": D,
    },
    "EAD": {
        "ead_category": T,
        "ead_valid_from": D,
        "ead_expiry": D,
    },
    "I-797": {
        "i797_notice_type": T,
        "i797_form_type": T,
        "i797_notice_date": D,
        "i797_petitioner": T,
        "i797_class": T,
        "i797_valid_from": D,
        "i797_valid_until": D,
    },
    "I-94": {
        "i94_class": T,
        "i94_most_recent_entry": D,
        "i94_admit_until": DT,
    },
    "Passport": {
        "passport_country": T,
        "passport_issue_date": D,
        "passport_expiry": D,
    },
    "Visa": {
        "visa_class": T,
        "visa_issuing_post": T,
        "visa_entries": T,
        "visa_issue_date": D,
        "visa_expiry": D,
    },
    "Green card": {
        "green_card_category": T,
        "green_card_resident_since": D,
        "green_card_expiry": D,
    },
}


# Facts the person types in for the tracker, because no document shows them.
ENTERED_SOURCE = "Entered by you"
ENTERED_FIELDS: dict[str, tuple[str, ValueType]] = {
    "entered_opt_first_start": ("First day of your post-completion OPT", D),
    "entered_cap_fiscal_year": ("Fiscal year your H-1B cap petition asks for", T),
    "entered_cap_status": ("Your H-1B cap petition's status", T),
    "entered_last_work_day": ("Last day of work at the job your status is based on", D),
    # "yes" when the person has had no job during OPT, so a count with no jobs isn't a guess.
    "entered_no_jobs": ("You haven't had a job during OPT", T),
}
CAP_STATUSES = {
    "pending": "Filed, no decision yet",
    "approved": "Approved",
    "ended": "Rejected, denied, revoked or withdrawn",
}


_PREFIXES = {
    "entered_": ENTERED_SOURCE,
    "i20_": "I-20",
    "ds2019_": "DS-2019",
    "ead_": "EAD",
    "i797_": "I-797",
    "i94_": "I-94",
    "passport_": "Passport",
    "visa_": "Visa",
    "green_card_": "Green card",
}


field_prefixes = tuple(_PREFIXES)


def field_label(key: str, with_document: bool = False) -> str:
    """with_document is for pages showing several documents' fields together."""
    if key in ENTERED_FIELDS:
        label = ENTERED_FIELDS[key][0]
        return f"{label} ({ENTERED_SOURCE.lower()})" if with_document else label
    document = ""
    for prefix, name in _PREFIXES.items():
        if key.startswith(prefix):
            key = key[len(prefix) :]
            document = name
            break
    label = key.replace("_", " ")
    if with_document and document:
        return f"{document} {label}"
    return label[0].upper() + label[1:]


def allowed_fields(document_type: str) -> dict[str, ValueType]:
    """Unknown document types get the core fields. Known types have their own date fields instead."""
    detailed = DOCUMENT_FIELDS.get(document_type)
    if detailed is None:
        return dict(CORE_FIELDS)
    return {"document_type": T, "status_or_class": T, **detailed}
