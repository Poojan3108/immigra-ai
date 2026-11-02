"""Checks uploaded documents in memory. Raw files are never written to disk or storage."""
from dataclasses import dataclass
from io import BytesIO

from PIL import Image
from pypdf import PdfReader

# Vercel rejects request bodies over 4.5 MB, and this leaves room for the form's own overhead.
MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_REQUEST_BYTES = MAX_FILE_BYTES + 64 * 1024
MAX_PDF_PAGES = 10
MAX_IMAGE_PIXELS = 40_000_000

UNSUPPORTED_MESSAGE = "Please upload a PDF, JPG or PNG file."
TOO_LARGE_MESSAGE = "That file is over 4 MB. Please upload a smaller copy, or only the pages you need."
UNREADABLE_MESSAGE = "We couldn't open that file. It may be damaged, so please try a new scan or photo."


class UploadRejected(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@dataclass
class CheckedDocument:
    content: bytes
    media_type: str
    page_count: int


def check_upload(content: bytes) -> CheckedDocument:
    """Goes by the file's contents, because its name and declared type can't be trusted."""
    if not content:
        raise UploadRejected("That file is empty. Please choose another one.")
    if len(content) > MAX_FILE_BYTES:
        raise UploadRejected(TOO_LARGE_MESSAGE)
    if content.startswith(b"%PDF-"):
        return _check_pdf(content)
    if content.startswith(b"\xff\xd8\xff"):
        return _check_image(content, "JPEG", "image/jpeg")
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return _check_image(content, "PNG", "image/png")
    raise UploadRejected(UNSUPPORTED_MESSAGE)


def _check_pdf(content: bytes) -> CheckedDocument:
    try:
        reader = PdfReader(BytesIO(content))
        encrypted = reader.is_encrypted
        page_count = 0 if encrypted else len(reader.pages)
    except Exception:
        raise UploadRejected(UNREADABLE_MESSAGE) from None
    if encrypted:
        raise UploadRejected("That PDF is password protected. Please remove the password and try again.")
    if page_count == 0:
        raise UploadRejected(UNREADABLE_MESSAGE)
    if page_count > MAX_PDF_PAGES:
        raise UploadRejected(f"That PDF has more than {MAX_PDF_PAGES} pages. Please upload only the pages you need.")
    return CheckedDocument(content, "application/pdf", page_count)


def _check_image(content: bytes, image_format: str, media_type: str) -> CheckedDocument:
    try:
        with Image.open(BytesIO(content), formats=[image_format]) as image:
            width, height = image.size
            if width * height <= MAX_IMAGE_PIXELS:
                image.verify()
    except Exception:
        raise UploadRejected(UNREADABLE_MESSAGE) from None
    if width * height > MAX_IMAGE_PIXELS:
        raise UploadRejected("That image is too large. Please upload a smaller copy.")
    return CheckedDocument(content, media_type, 1)
