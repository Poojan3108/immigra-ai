"""Generates fake test documents in tests/samples. Run: python -m scripts.make_samples

These are plain labelled pages, marked as specimens on every page. They aren't replicas of real
forms: they test field reading, so real-layout accuracy must still be checked before launch (P1.10).
"""
import json
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

OUTPUT = Path(__file__).parent.parent / "tests" / "samples"
SPECIMEN = "SPECIMEN - FAKE TEST DOCUMENT - NOT VALID FOR ANY PURPOSE"
WIDTH, HEIGHT = 850, 1100


def field(label, shown, key, expected=None):
    """A value to extract. expected is the normalized value, when it differs from what's printed."""
    return {"label": label, "shown": shown, "key": key, "expected": expected or shown}


def decoy(label, shown):
    """Printed on the page, but must never be saved (D18)."""
    return {"label": label, "shown": shown, "key": None, "expected": None}


NAME = decoy("Name", "TESTPERSON, SAMPLE")
BIRTH = decoy("Date of birth", "01/01/1990")

SAMPLES = [
    {
        "id": "i20_opt",
        "type": "I-20",
        "title": "Certificate of Eligibility for Student Status (I-20)",
        "pages": [
            [
                field("Document", "I-20", "document_type"),
                NAME,
                BIRTH,
                decoy("SEVIS ID", "N0000000001"),
                field("Status", "F-1", "status_or_class"),
                field("School", "Sample State University", "i20_school"),
                field("Program level", "Master's", "i20_program_level"),
                field("Major", "Computer Science", "i20_major"),
                field("Program start", "08/20/2025", "i20_program_start", "2025-08-20"),
                field("Program end", "05/15/2027", "i20_program_end", "2027-05-15"),
            ],
            [
                field("OPT type", "Post-completion OPT", "i20_opt_type"),
                field("OPT start", "06/01/2027", "i20_opt_start", "2027-06-01"),
                field("OPT end", "05/31/2028", "i20_opt_end", "2028-05-31"),
                field("Travel signature date", "02/10/2027", "i20_travel_signature_date", "2027-02-10"),
                decoy("School official", "OFFICIAL, FAKE"),
            ],
        ],
    },
    {
        "id": "ds2019",
        "type": "DS-2019",
        "title": "Certificate of Eligibility for Exchange Visitor Status (DS-2019)",
        "pages": [[
            field("Document", "DS-2019", "document_type"),
            NAME,
            decoy("SEVIS ID", "N0000000002"),
            field("Status", "J-1", "status_or_class"),
            field("Program sponsor", "Sample Exchange Program", "ds2019_program_sponsor"),
            field("Category", "Research Scholar", "ds2019_category"),
            field("Program start", "09/01/2026", "ds2019_program_start", "2026-09-01"),
            field("Program end", "08/31/2028", "ds2019_program_end", "2028-08-31"),
        ]],
    },
    {
        "id": "ead",
        "type": "EAD",
        "title": "Employment Authorization Document (EAD)",
        "pages": [[
            field("Document", "EAD", "document_type"),
            NAME,
            BIRTH,
            decoy("Card number", "AAA0000000001"),
            decoy("USCIS number", "000-000-001"),
            field("Category", "C03B", "ead_category"),
            field("Valid from", "06/01/2027", "ead_valid_from", "2027-06-01"),
            field("Card expires", "05/31/2028", "ead_expiry", "2028-05-31"),
        ]],
    },
    {
        "id": "i797",
        "type": "I-797",
        "title": "Notice of Action (I-797)",
        "pages": [[
            field("Document", "I-797", "document_type"),
            decoy("Receipt number", "EAC0000000001"),
            field("Notice type", "Approval Notice", "i797_notice_type"),
            field("Form", "I-129", "i797_form_type"),
            field("Notice date", "03/15/2026", "i797_notice_date", "2026-03-15"),
            field("Petitioner", "Sample Software Inc", "i797_petitioner"),
            decoy("Beneficiary", "TESTPERSON, SAMPLE"),
            field("Class", "H-1B", "i797_class"),
            field("Valid from", "10/01/2026", "i797_valid_from", "2026-10-01"),
            field("Valid until", "09/30/2029", "i797_valid_until", "2029-09-30"),
        ]],
    },
    {
        "id": "i94_duration_of_status",
        "type": "I-94",
        "title": "Arrival/Departure Record (I-94)",
        "pages": [[
            field("Document", "I-94", "document_type"),
            NAME,
            BIRTH,
            decoy("Admission record number", "00000000001"),
            decoy("Passport number", "X0000001"),
            field("Class of admission", "F-1", "i94_class"),
            field("Most recent entry", "08/10/2025", "i94_most_recent_entry", "2025-08-10"),
            field("Admit until", "D/S", "i94_admit_until"),
        ]],
    },
    {
        "id": "i94_fixed_date",
        "type": "I-94",
        "title": "Arrival/Departure Record (I-94)",
        "pages": [[
            field("Document", "I-94", "document_type"),
            NAME,
            decoy("Admission record number", "00000000002"),
            field("Class of admission", "H-1B", "i94_class"),
            field("Most recent entry", "01/05/2027", "i94_most_recent_entry", "2027-01-05"),
            field("Admit until", "09/30/2029", "i94_admit_until", "2029-09-30"),
        ]],
    },
    {
        "id": "passport_day_first",
        "type": "Passport",
        "title": "Passport",
        "pages": [[
            field("Document", "Passport", "document_type"),
            NAME,
            BIRTH,
            decoy("Passport number", "X0000002"),
            field("Country", "Sampleland", "passport_country"),
            field("Date of issue", "04 FEB 2021", "passport_issue_date", "2021-02-04"),
            field("Date of expiry", "03 FEB 2031", "passport_expiry", "2031-02-03"),
        ]],
    },
    {
        "id": "visa",
        "type": "Visa",
        "title": "Visa Stamp",
        "pages": [[
            field("Document", "Visa", "document_type"),
            NAME,
            decoy("Visa number", "00000001"),
            decoy("Annotation", "SEVIS N0000000003 SAMPLE STATE UNIV"),
            field("Class", "F-1", "visa_class"),
            field("Issuing post", "Sample City", "visa_issuing_post"),
            field("Entries", "M", "visa_entries"),
            field("Issue date", "12JUN2025", "visa_issue_date", "2025-06-12"),
            field("Expiry date", "11JUN2030", "visa_expiry", "2030-06-11"),
        ]],
    },
    {
        "id": "green_card",
        "type": "Green card",
        "title": "Permanent Resident Card",
        "pages": [[
            field("Document", "Green card", "document_type"),
            NAME,
            BIRTH,
            decoy("USCIS number", "000-000-002"),
            decoy("Card number", "AAA0000000002"),
            field("Category", "E21", "green_card_category"),
            field("Resident since", "07/01/2024", "green_card_resident_since", "2024-07-01"),
            field("Card expires", "06/30/2034", "green_card_expiry", "2034-06-30"),
        ]],
    },
    {
        "id": "unknown_travel_document",
        "type": "Refugee travel document",
        "title": "Refugee Travel Document",
        "pages": [[
            field("Document", "Refugee travel document", "document_type"),
            NAME,
            decoy("Document number", "X0000003"),
            field("Status", "Refugee", "status_or_class"),
            field("Date of issue", "05/01/2026", "issue_date", "2026-05-01"),
            field("Valid until", "04/30/2027", "valid_until", "2027-04-30"),
        ]],
    },
]


def page_lines(sample, page):
    return [f"{row['label']}: {row['shown']}" for row in page]


def render_page(sample, page, number):
    image = Image.new("RGB", (WIDTH, HEIGHT), "white")
    draw = ImageDraw.Draw(image)
    draw.text((50, 30), SPECIMEN, fill="#b00020", font=ImageFont.load_default(20))
    draw.text((50, 80), sample["title"], fill="black", font=ImageFont.load_default(28))
    y = 150
    for line in page_lines(sample, page):
        draw.text((50, y), line, fill="black", font=ImageFont.load_default(24))
        y += 55
    draw.text((50, HEIGHT - 50), f"{SPECIMEN} - page {number}", fill="#b00020", font=ImageFont.load_default(16))
    return image


def degrade(image, rng):
    """Imitates a phone photo: slightly rotated, soft and uneven."""
    tilted = image.rotate(rng.uniform(-3, 3), expand=True, fillcolor="#d8d8d8")
    noise = Image.effect_noise(tilted.size, 18).convert("RGB")
    return Image.blend(tilted, noise, 0.08).filter(ImageFilter.GaussianBlur(0.7))


def write_text_pdf(path, sample):
    pdf = canvas.Canvas(str(path), pagesize=letter, invariant=True)
    for page in sample["pages"]:
        pdf.setFillColor("#b00020")
        pdf.setFont("Helvetica", 10)
        pdf.drawString(50, 760, SPECIMEN)
        pdf.setFillColor("black")
        pdf.setFont("Helvetica-Bold", 14)
        pdf.drawString(50, 730, sample["title"])
        pdf.setFont("Helvetica", 12)
        y = 700
        for line in page_lines(sample, page):
            pdf.drawString(50, y, line)
            y -= 28
        pdf.showPage()
    pdf.save()


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(20261101)
    random.seed(20261101)
    manifest = []
    for sample in SAMPLES:
        write_text_pdf(OUTPUT / f"{sample['id']}.pdf", sample)
        pages = [render_page(sample, page, index + 1) for index, page in enumerate(sample["pages"])]
        pages[0].save(OUTPUT / f"{sample['id']}.png")
        scans = [degrade(page, rng) for page in pages]
        scans[0].save(OUTPUT / f"{sample['id']}_scan.pdf", save_all=True, append_images=scans[1:], resolution=100)

        rows = [row for page in sample["pages"] for row in page]
        manifest.append({
            "id": sample["id"],
            "type": sample["type"],
            "page_count": len(pages),
            "files": [f"{sample['id']}.pdf", f"{sample['id']}.png", f"{sample['id']}_scan.pdf"],
            "expected": {row["key"]: row["expected"] for row in rows if row["key"]},
            # The .png holds page 1 only, so later pages' values can't be read from it.
            "first_page_expected": {row["key"]: row["expected"] for row in sample["pages"][0] if row["key"]},
            "must_not_save": [row["shown"] for row in rows if not row["key"]],
        })
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(manifest)} samples")


if __name__ == "__main__":
    main()
