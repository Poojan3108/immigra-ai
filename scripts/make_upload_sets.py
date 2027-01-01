"""Makes fake documents grouped by person, for trying the app by hand. Run: python -m scripts.make_upload_sets

Each folder in tests/samples/upload_sets is one made-up person whose documents agree with each other, so their
profile, deadlines and travel plan make sense together. Use one account per person. Every page is marked as a
specimen, and no value belongs to a real person. Dates are set around December 2026 so the deadlines show up.
"""
import random
from pathlib import Path

from scripts.make_samples import BIRTH, NAME, decoy, degrade, field, render_page, write_text_pdf

OUTPUT = Path(__file__).parent.parent / "tests" / "samples" / "upload_sets"


def doc(file_name, kind, title, *rows):
    return {"file": file_name, "type": kind, "title": title, "pages": [list(rows)]}


PEOPLE = {
    "01_F1_student_on_OPT": {
        "about": "F-1 student who finished a master's and is working on post-completion OPT. Visa stamp has expired.",
        "try": [
            "Deadlines: OPT ends May 31, 2027, then the 30 days after it. Add job dates on 'Add job dates' to see the unemployment count.",
            "Travel: Mexico for 10 days -> automatic visa revalidation 'may apply'.",
            "Travel: India, Feb 15 to Mar 10, 2027 -> new visa needed, and the travel signature (Aug 1, 2026) is too old by return.",
        ],
        "photo": "05_Passport.pdf",
        "docs": [
            doc("01_I-20_student_form.pdf", "I-20", "Certificate of Eligibility for Student Status (I-20)",
                field("Document", "I-20", "document_type"), NAME, BIRTH, decoy("SEVIS ID", "N0000000101"),
                field("Status", "F-1", "status_or_class"), field("School", "Sample State University", "i20_school"),
                field("Program level", "Master's", "i20_program_level"), field("Major", "Computer Science", "i20_major"),
                field("Program start", "08/20/2024", "i20_program_start"), field("Program end", "05/15/2026", "i20_program_end"),
                field("OPT type", "Post-completion OPT", "i20_opt_type"), field("OPT start", "06/01/2026", "i20_opt_start"),
                field("OPT end", "05/31/2027", "i20_opt_end"), field("Travel signature date", "08/01/2026", "i20_travel_signature_date")),
            doc("02_EAD_work_permit_OPT.pdf", "EAD", "Employment Authorization Document (EAD)",
                field("Document", "EAD", "document_type"), NAME, BIRTH, decoy("Card number", "AAA0000000101"),
                field("Category", "C03B", "ead_category"), field("Valid from", "06/01/2026", "ead_valid_from"),
                field("Card expires", "05/31/2027", "ead_expiry")),
            doc("03_I-94_arrival_record.pdf", "I-94", "Arrival/Departure Record (I-94)",
                field("Document", "I-94", "document_type"), NAME, decoy("Admission record number", "00000000101"),
                field("Class of admission", "F-1", "i94_class"), field("Most recent entry", "08/10/2024", "i94_most_recent_entry"),
                field("Admit until", "D/S", "i94_admit_until")),
            doc("04_Visa_stamp_F1_expired.pdf", "Visa", "Visa Stamp",
                field("Document", "Visa", "document_type"), NAME, decoy("Visa number", "00000101"),
                field("Class", "F-1", "visa_class"), field("Issuing post", "Sample City", "visa_issuing_post"),
                field("Entries", "M", "visa_entries"), field("Issue date", "12JUN2024", "visa_issue_date"),
                field("Expiry date", "01OCT2026", "visa_expiry")),
            doc("05_Passport.pdf", "Passport", "Passport",
                field("Document", "Passport", "document_type"), NAME, BIRTH, decoy("Passport number", "X0000101"),
                field("Country", "Sampleland", "passport_country"), field("Date of issue", "04 FEB 2020", "passport_issue_date"),
                field("Date of expiry", "03 FEB 2030", "passport_expiry")),
        ],
    },
    "02_H1B_worker": {
        "about": "H-1B worker. The passport expires early, so the I-94 ends before the H-1B approval does.",
        "try": [
            "Deadlines: a 'documents don't match' warning (I-94 ends before the I-797), and the passport date.",
            "Deadlines: add a last day of work on 'Add job dates' to see the 60 days after a job ends.",
            "Travel: any trip after Jan 2027 -> passport expires within six months of return.",
            "Travel: Canada for 7 days -> visa still valid.",
        ],
        "docs": [
            doc("01_I-797_H1B_approval_notice.pdf", "I-797", "Notice of Action (I-797)",
                field("Document", "I-797", "document_type"), decoy("Receipt number", "EAC0000000201"),
                field("Notice type", "Approval Notice", "i797_notice_type"), field("Form", "I-129", "i797_form_type"),
                field("Notice date", "03/15/2026", "i797_notice_date"), field("Petitioner", "Sample Software Inc", "i797_petitioner"),
                field("Class", "H-1B", "i797_class"), field("Valid from", "10/01/2026", "i797_valid_from"),
                field("Valid until", "09/30/2029", "i797_valid_until")),
            doc("02_I-94_arrival_record.pdf", "I-94", "Arrival/Departure Record (I-94)",
                field("Document", "I-94", "document_type"), NAME, decoy("Admission record number", "00000000201"),
                field("Class of admission", "H-1B", "i94_class"), field("Most recent entry", "10/05/2026", "i94_most_recent_entry"),
                field("Admit until", "06/30/2027", "i94_admit_until")),
            doc("03_Visa_stamp_H1B.pdf", "Visa", "Visa Stamp",
                field("Document", "Visa", "document_type"), NAME, decoy("Visa number", "00000201"),
                field("Class", "H-1B", "visa_class"), field("Issuing post", "Sample City", "visa_issuing_post"),
                field("Entries", "M", "visa_entries"), field("Issue date", "15SEP2026", "visa_issue_date"),
                field("Expiry date", "14SEP2029", "visa_expiry")),
            doc("04_Passport_expires_2027.pdf", "Passport", "Passport",
                field("Document", "Passport", "document_type"), NAME, BIRTH, decoy("Passport number", "X0000201"),
                field("Country", "Sampleland", "passport_country"), field("Date of issue", "01 JUL 2017", "passport_issue_date"),
                field("Date of expiry", "30 JUN 2027", "passport_expiry")),
        ],
    },
    "03_J1_exchange_scholar": {
        "about": "J-1 research scholar. J-1 has no rule-based deadlines yet, so only printed dates are tracked.",
        "try": [
            "Deadlines: the DS-2019 program end, and a note that J-1 has no rule-based deadlines yet.",
            "Travel: Jamaica for 2 weeks with the visa still valid -> fine; the plan says J-1 travel rules aren't built yet.",
        ],
        "docs": [
            doc("01_DS-2019_exchange_form.pdf", "DS-2019", "Certificate of Eligibility for Exchange Visitor Status (DS-2019)",
                field("Document", "DS-2019", "document_type"), NAME, decoy("SEVIS ID", "N0000000301"),
                field("Status", "J-1", "status_or_class"), field("Program sponsor", "Sample Exchange Program", "ds2019_program_sponsor"),
                field("Category", "Research Scholar", "ds2019_category"), field("Program start", "09/01/2026", "ds2019_program_start"),
                field("Program end", "08/31/2028", "ds2019_program_end")),
            doc("02_I-94_arrival_record.pdf", "I-94", "Arrival/Departure Record (I-94)",
                field("Document", "I-94", "document_type"), NAME, decoy("Admission record number", "00000000301"),
                field("Class of admission", "J-1", "i94_class"), field("Most recent entry", "08/25/2026", "i94_most_recent_entry"),
                field("Admit until", "D/S", "i94_admit_until")),
            doc("03_Visa_stamp_J1.pdf", "Visa", "Visa Stamp",
                field("Document", "Visa", "document_type"), NAME, decoy("Visa number", "00000301"),
                field("Class", "J-1", "visa_class"), field("Issuing post", "Sample City", "visa_issuing_post"),
                field("Entries", "M", "visa_entries"), field("Issue date", "01JUL2026", "visa_issue_date"),
                field("Expiry date", "30JUN2028", "visa_expiry")),
            doc("04_Passport.pdf", "Passport", "Passport",
                field("Document", "Passport", "document_type"), NAME, BIRTH, decoy("Passport number", "X0000301"),
                field("Country", "Sampleland", "passport_country"), field("Date of issue", "10 MAR 2022", "passport_issue_date"),
                field("Date of expiry", "09 MAR 2032", "passport_expiry")),
        ],
    },
    "04_green_card_holder": {
        "about": "Permanent resident (green card holder).",
        "try": [
            "Travel: Jan 5 to Jul 24, 2027 (200 days) -> 'more than 180 days away'.",
            "Travel: Jan 5, 2027 to Feb 9, 2028 (a year or more) -> needs a reentry permit, and a referral.",
        ],
        "docs": [
            doc("01_Green_card.pdf", "Green card", "Permanent Resident Card",
                field("Document", "Green card", "document_type"), NAME, BIRTH, decoy("USCIS number", "000-000-401"),
                decoy("Card number", "AAA0000000401"), field("Category", "IR1", "green_card_category"),
                field("Resident since", "03/01/2022", "green_card_resident_since"), field("Card expires", "03/01/2032", "green_card_expiry")),
            doc("02_Passport.pdf", "Passport", "Passport",
                field("Document", "Passport", "document_type"), NAME, BIRTH, decoy("Passport number", "X0000401"),
                field("Country", "Sampleland", "passport_country"), field("Date of issue", "15 MAY 2023", "passport_issue_date"),
                field("Date of expiry", "14 MAY 2033", "passport_expiry")),
        ],
    },
    "05_H4_spouse_pending_green_card": {
        "about": "H-4 spouse with a pending green card application (EAD category C09).",
        "try": [
            "Travel: any trip -> 'leaving could cancel your green card application', with the H-4 exception named and a referral.",
            "Travel: tick 'I have an approved advance parole document' -> the warning becomes a checklist item.",
        ],
        "docs": [
            doc("01_EAD_work_permit_C09.pdf", "EAD", "Employment Authorization Document (EAD)",
                field("Document", "EAD", "document_type"), NAME, BIRTH, decoy("Card number", "AAA0000000501"),
                field("Category", "C09", "ead_category"), field("Valid from", "03/01/2026", "ead_valid_from"),
                field("Card expires", "02/28/2028", "ead_expiry")),
            doc("02_I-797_H4_approval_notice.pdf", "I-797", "Notice of Action (I-797)",
                field("Document", "I-797", "document_type"), decoy("Receipt number", "EAC0000000501"),
                field("Notice type", "Approval Notice", "i797_notice_type"), field("Form", "I-539", "i797_form_type"),
                field("Notice date", "04/01/2026", "i797_notice_date"), field("Class", "H-4", "i797_class"),
                field("Valid from", "10/01/2026", "i797_valid_from"), field("Valid until", "09/30/2029", "i797_valid_until")),
            doc("03_Passport.pdf", "Passport", "Passport",
                field("Document", "Passport", "document_type"), NAME, BIRTH, decoy("Passport number", "X0000501"),
                field("Country", "Sampleland", "passport_country"), field("Date of issue", "20 AUG 2021", "passport_issue_date"),
                field("Date of expiry", "19 AUG 2031", "passport_expiry")),
        ],
    },
    "06_TPS_holder": {
        "about": "Person with Temporary Protected Status (EAD category A12).",
        "try": [
            "Travel: any trip -> the plan is replaced by a referral to an immigration attorney.",
            "Deadlines: the EAD expiry, and a note that TPS has no rule-based deadlines yet.",
        ],
        "docs": [
            doc("01_EAD_work_permit_TPS.pdf", "EAD", "Employment Authorization Document (EAD)",
                field("Document", "EAD", "document_type"), NAME, BIRTH, decoy("Card number", "AAA0000000601"),
                field("Status", "TPS", "status_or_class"), field("Category", "A12", "ead_category"),
                field("Valid from", "09/10/2025", "ead_valid_from"), field("Card expires", "09/09/2027", "ead_expiry")),
            doc("02_Passport.pdf", "Passport", "Passport",
                field("Document", "Passport", "document_type"), NAME, BIRTH, decoy("Passport number", "X0000601"),
                field("Country", "Sampleland", "passport_country"), field("Date of issue", "02 JAN 2019", "passport_issue_date"),
                field("Date of expiry", "01 JAN 2029", "passport_expiry")),
        ],
    },
    "07_refugee": {
        "about": "Refugee with a refugee travel document, a type without its own field list.",
        "try": [
            "Upload: the type isn't in the main list, so it's read as 'Other immigration document' with core fields only.",
            "Travel: any trip -> referral, since leaving can affect refugee status.",
        ],
        "docs": [
            doc("01_Refugee_travel_document.pdf", "Refugee travel document", "Refugee Travel Document",
                field("Document", "Refugee travel document", "document_type"), NAME, decoy("Document number", "X0000701"),
                field("Status", "Refugee", "status_or_class"), field("Date of issue", "05/01/2026", "issue_date"),
                field("Valid until", "04/30/2027", "valid_until")),
        ],
    },
    "08_F1_last_semester_masters": {
        "about": "F-1 student in the 4th and last semester of a master's (spring 2027). No OPT yet.",
        "try": [
            "Deadlines: program ends May 15, 2027, then the 30 days after it (with the court-order note once it's reviewed).",
            "Travel: Dec 2027 winter trip is after graduation -> 'Ends before you come back: program end date on your I-20'.",
            "Travel: Mar 10 to Mar 20, 2027 spring break -> I-20 endorsed for re-entry in the checklist, visa still valid.",
            "Ask: 'When can I apply for OPT after my master's?'",
        ],
        "docs": [
            doc("01_I-20_student_form.pdf", "I-20", "Certificate of Eligibility for Student Status (I-20)",
                field("Document", "I-20", "document_type"), NAME, BIRTH, decoy("SEVIS ID", "N0000000801"),
                field("Status", "F-1", "status_or_class"), field("School", "Sample State University", "i20_school"),
                field("Program level", "Master's", "i20_program_level"), field("Major", "Data Science", "i20_major"),
                field("Program start", "01/15/2025", "i20_program_start"), field("Program end", "05/15/2027", "i20_program_end"),
                field("Travel signature date", "12/10/2026", "i20_travel_signature_date")),
            doc("02_I-94_arrival_record.pdf", "I-94", "Arrival/Departure Record (I-94)",
                field("Document", "I-94", "document_type"), NAME, decoy("Admission record number", "00000000801"),
                field("Class of admission", "F-1", "i94_class"), field("Most recent entry", "01/08/2025", "i94_most_recent_entry"),
                field("Admit until", "D/S", "i94_admit_until")),
            doc("03_Visa_stamp_F1.pdf", "Visa", "Visa Stamp",
                field("Document", "Visa", "document_type"), NAME, decoy("Visa number", "00000801"),
                field("Class", "F-1", "visa_class"), field("Issuing post", "Sample City", "visa_issuing_post"),
                field("Entries", "M", "visa_entries"), field("Issue date", "01NOV2024", "visa_issue_date"),
                field("Expiry date", "31OCT2029", "visa_expiry")),
            doc("04_Passport.pdf", "Passport", "Passport",
                field("Document", "Passport", "document_type"), NAME, BIRTH, decoy("Passport number", "X0000801"),
                field("Country", "Sampleland", "passport_country"), field("Date of issue", "12 SEP 2022", "passport_issue_date"),
                field("Date of expiry", "11 SEP 2032", "passport_expiry")),
        ],
    },
    "09_H1B_one_year_in": {
        "about": "H-1B employee one year into a three-year approval (started Oct 1, 2025).",
        "try": [
            "Deadlines: I-797 approval and I-94 both end Sep 30, 2028; the visa ends Jul 31, 2028.",
            "Deadlines: add a last day of work on 'Add job dates' to see the 60 days after a job ends.",
            "Travel: Aug 10 to Aug 30, 2028 -> visa expires before return, so a new visa stamp is needed.",
            "Ask: 'How long can an H-1B worker stay after their job ends?'",
        ],
        "docs": [
            doc("01_I-797_H1B_approval_notice.pdf", "I-797", "Notice of Action (I-797)",
                field("Document", "I-797", "document_type"), decoy("Receipt number", "EAC0000000901"),
                field("Notice type", "Approval Notice", "i797_notice_type"), field("Form", "I-129", "i797_form_type"),
                field("Notice date", "06/20/2025", "i797_notice_date"), field("Petitioner", "Sample Analytics LLC", "i797_petitioner"),
                field("Class", "H-1B", "i797_class"), field("Valid from", "10/01/2025", "i797_valid_from"),
                field("Valid until", "09/30/2028", "i797_valid_until")),
            doc("02_I-94_arrival_record.pdf", "I-94", "Arrival/Departure Record (I-94)",
                field("Document", "I-94", "document_type"), NAME, decoy("Admission record number", "00000000901"),
                field("Class of admission", "H-1B", "i94_class"), field("Most recent entry", "09/25/2025", "i94_most_recent_entry"),
                field("Admit until", "09/30/2028", "i94_admit_until")),
            doc("03_Visa_stamp_H1B.pdf", "Visa", "Visa Stamp",
                field("Document", "Visa", "document_type"), NAME, decoy("Visa number", "00000901"),
                field("Class", "H-1B", "visa_class"), field("Issuing post", "Sample City", "visa_issuing_post"),
                field("Entries", "M", "visa_entries"), field("Issue date", "01AUG2025", "visa_issue_date"),
                field("Expiry date", "31JUL2028", "visa_expiry")),
            doc("04_Passport.pdf", "Passport", "Passport",
                field("Document", "Passport", "document_type"), NAME, BIRTH, decoy("Passport number", "X0000901"),
                field("Country", "Sampleland", "passport_country"), field("Date of issue", "05 APR 2023", "passport_issue_date"),
                field("Date of expiry", "04 APR 2033", "passport_expiry")),
        ],
    },
    "10_H4_spouse_no_EAD": {
        "about": "H-4 spouse of an H-1B worker. No EAD (work permit) yet.",
        "try": [
            "Deadlines: printed dates only, with a note that H-4 has no rule-based deadlines yet.",
            "Travel: Canada for 5 days -> visa still valid; the plan says H-4 travel rules aren't built yet.",
            "Ask: 'Can a spouse in H-4 status get a work permit?'",
        ],
        "docs": [
            doc("01_I-797_H4_approval_notice.pdf", "I-797", "Notice of Action (I-797)",
                field("Document", "I-797", "document_type"), decoy("Receipt number", "EAC0000001001"),
                field("Notice type", "Approval Notice", "i797_notice_type"), field("Form", "I-539", "i797_form_type"),
                field("Notice date", "07/15/2025", "i797_notice_date"), field("Class", "H-4", "i797_class"),
                field("Valid from", "10/01/2025", "i797_valid_from"), field("Valid until", "09/30/2028", "i797_valid_until")),
            doc("02_I-94_arrival_record.pdf", "I-94", "Arrival/Departure Record (I-94)",
                field("Document", "I-94", "document_type"), NAME, decoy("Admission record number", "00000001001"),
                field("Class of admission", "H-4", "i94_class"), field("Most recent entry", "10/03/2025", "i94_most_recent_entry"),
                field("Admit until", "09/30/2028", "i94_admit_until")),
            doc("03_Visa_stamp_H4.pdf", "Visa", "Visa Stamp",
                field("Document", "Visa", "document_type"), NAME, decoy("Visa number", "00001001"),
                field("Class", "H-4", "visa_class"), field("Issuing post", "Sample City", "visa_issuing_post"),
                field("Entries", "M", "visa_entries"), field("Issue date", "05AUG2025", "visa_issue_date"),
                field("Expiry date", "31JUL2028", "visa_expiry")),
            doc("04_Passport.pdf", "Passport", "Passport",
                field("Document", "Passport", "document_type"), NAME, BIRTH, decoy("Passport number", "X0001001"),
                field("Country", "Sampleland", "passport_country"), field("Date of issue", "18 JUN 2021", "passport_issue_date"),
                field("Date of expiry", "17 JUN 2031", "passport_expiry")),
        ],
    },
    "11_F1_STEM_OPT_second_year": {
        "about": "F-1 student in the second year of OPT, on the 24-month STEM extension (first OPT Jun 2025 to May 2026).",
        "try": [
            "Deadlines: STEM OPT ends May 31, 2028, then the 30 days after it.",
            "Deadlines: on 'Add job dates', enter first OPT start Jun 1, 2025 and a job, to see the 150-day unemployment count.",
            "Travel: Feb 1 to Feb 20, 2027 -> travel signature (Jul 15, 2026) too old by return; ask the DSO for a new one.",
            "Ask: 'How many days of unemployment are allowed on STEM OPT?'",
        ],
        "docs": [
            doc("01_I-20_STEM_OPT.pdf", "I-20", "Certificate of Eligibility for Student Status (I-20)",
                field("Document", "I-20", "document_type"), NAME, BIRTH, decoy("SEVIS ID", "N0000001101"),
                field("Status", "F-1", "status_or_class"), field("School", "Sample Tech Institute", "i20_school"),
                field("Program level", "Master's", "i20_program_level"), field("Major", "Electrical Engineering", "i20_major"),
                field("Program start", "08/22/2023", "i20_program_start"), field("Program end", "05/15/2025", "i20_program_end"),
                field("OPT type", "STEM OPT extension", "i20_opt_type"), field("OPT start", "06/01/2026", "i20_opt_start"),
                field("OPT end", "05/31/2028", "i20_opt_end"), field("Travel signature date", "07/15/2026", "i20_travel_signature_date")),
            doc("02_EAD_STEM_OPT_C03C.pdf", "EAD", "Employment Authorization Document (EAD)",
                field("Document", "EAD", "document_type"), NAME, BIRTH, decoy("Card number", "AAA0000001101"),
                field("Category", "C03C", "ead_category"), field("Valid from", "06/01/2026", "ead_valid_from"),
                field("Card expires", "05/31/2028", "ead_expiry")),
            doc("03_I-94_arrival_record.pdf", "I-94", "Arrival/Departure Record (I-94)",
                field("Document", "I-94", "document_type"), NAME, decoy("Admission record number", "00000001101"),
                field("Class of admission", "F-1", "i94_class"), field("Most recent entry", "08/15/2023", "i94_most_recent_entry"),
                field("Admit until", "D/S", "i94_admit_until")),
            doc("04_Visa_stamp_F1.pdf", "Visa", "Visa Stamp",
                field("Document", "Visa", "document_type"), NAME, decoy("Visa number", "00001101"),
                field("Class", "F-1", "visa_class"), field("Issuing post", "Sample City", "visa_issuing_post"),
                field("Entries", "M", "visa_entries"), field("Issue date", "02AUG2023", "visa_issue_date"),
                field("Expiry date", "01AUG2028", "visa_expiry")),
            doc("05_Passport.pdf", "Passport", "Passport",
                field("Document", "Passport", "document_type"), NAME, BIRTH, decoy("Passport number", "X0001101"),
                field("Country", "Sampleland", "passport_country"), field("Date of issue", "30 JAN 2022", "passport_issue_date"),
                field("Date of expiry", "29 JAN 2032", "passport_expiry")),
        ],
    },
}


def write_bad_files(folder: Path) -> None:
    """Files the upload page should refuse, each with a clear message."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "01_not_really_a_pdf.pdf").write_text("This is plain text with a .pdf name.\n", encoding="utf-8")
    pages = [[field("Document", "Passport", "document_type"), field("Page", str(n), "status_or_class")] for n in range(1, 13)]
    write_text_pdf(folder / "02_too_many_pages_12.pdf", {"title": "Twelve page document", "pages": pages})
    (folder / "03_empty_file.pdf").write_bytes(b"")


def main() -> None:
    rng = random.Random(20261228)
    lines = [
        "FAKE DOCUMENTS FOR TRYING THE APP BY HAND",
        "Every page says SPECIMEN. None of these belong to a real person. Never add real documents here.",
        "",
        "Use one account per person, so one person's documents don't mix with another's.",
        "Upload each file at /documents/upload, check the details on the review screen, then confirm.",
        "Files ending in _phone_photo show how a phone picture is handled.",
        "",
    ]
    for folder_name, person in PEOPLE.items():
        folder = OUTPUT / folder_name
        folder.mkdir(parents=True, exist_ok=True)
        for item in person["docs"]:
            write_text_pdf(folder / item["file"], item)
            if item["file"] == person.get("photo"):
                photo = degrade(render_page(item, item["pages"][0], 1), rng)
                photo.save(folder / item["file"].replace(".pdf", "_phone_photo.png"))
        lines += [f"== {folder_name}", person["about"], "Files: " + ", ".join(d["file"] for d in person["docs"]), "Try:"]
        lines += [f"  - {step}" for step in person["try"]] + [""]
    write_bad_files(OUTPUT / "12_files_that_should_be_rejected")
    lines += [
        "== 12_files_that_should_be_rejected",
        "Each should be refused with a clear message: a text file named .pdf, a 12-page PDF (the limit is 10), and an empty file.",
        "",
    ]
    (OUTPUT / "README.txt").write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {len(PEOPLE)} people and the rejected-files set to {OUTPUT}")


if __name__ == "__main__":
    main()
