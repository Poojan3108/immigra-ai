import re
import tempfile
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfWriter

from app import auth, document_reader, profile, uploads
from app.main import ACCESS_COOKIE, app

SAMPLES = Path(__file__).parent / "samples"
URL = "/documents/upload"
USER = auth.User("user-1", "person@example.com")


def _png(width=10, height=10, padding=0) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (width, height), "white").save(buffer, "PNG")
    return buffer.getvalue() + b"\0" * padding


def _pdf(pages=1, password=None) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(100, 100)
    if password:
        writer.encrypt(password)
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(auth, "get_user", lambda token: USER)
    monkeypatch.setattr(document_reader, "detect_type", lambda document: "I-20")
    monkeypatch.setattr(document_reader, "extract_fields", lambda document, document_type: {})
    monkeypatch.setattr(profile, "current_fields", lambda user_id, document_type: {})
    client = TestClient(app, follow_redirects=False)
    client.cookies.set(ACCESS_COOKIE, "good-access")
    return client


def _upload(client, content, name="document.pdf", media_type="application/pdf"):
    return client.post(URL, files={"document": (name, content, media_type)})


def _error(response) -> str:
    """Only the error box, because the page's normal text also mentions file types and sizes."""
    match = re.search(r'class="error"[^>]*>(.*?)</p>', response.text)
    return match[1] if match else ""


def test_upload_requires_login():
    anonymous = TestClient(app, follow_redirects=False)

    for response in (anonymous.get(URL), _upload(anonymous, _pdf())):
        assert response.headers["location"] == "/login"


@pytest.mark.parametrize("name", ["i20_opt.pdf", "i20_opt_scan.pdf", "passport_day_first.png"])
def test_sample_documents_are_accepted(client, name):
    response = _upload(client, (SAMPLES / name).read_bytes(), name)

    assert response.status_code == 200
    assert "passed its checks" in response.text


def test_page_count_is_reported(client):
    assert "(2 pages)" in _upload(client, (SAMPLES / "i20_opt.pdf").read_bytes()).text


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"", "empty"),
        (b"just some text", "PDF, JPG or PNG"),
        (b"MZ\x90\x00 pretending to be a program", "PDF, JPG or PNG"),
        (b"%PDF-1.7 this is not really a pdf", "couldn&#39;t open"),
        (b"\x89PNG\r\n\x1a\n this is not really a png", "couldn&#39;t open"),
        (b"\xff\xd8\xff this is not really a jpeg", "couldn&#39;t open"),
        (_pdf(11), "more than 10 pages"),
        (_pdf(1, password="secret"), "password protected"),
        (_png(padding=uploads.MAX_FILE_BYTES), "over 4 MB"),
    ],
    ids=["empty", "text", "program", "fake-pdf", "fake-png", "fake-jpeg", "too-many-pages", "encrypted", "too-large"],
)
def test_bad_files_are_rejected_with_a_clear_message(client, content, message):
    response = _upload(client, content)

    assert response.status_code == 400
    assert message in _error(response)


def test_contents_decide_the_type_not_the_file_name(client):
    response = _upload(client, b"just some text", "real.pdf")

    assert response.status_code == 400
    assert "PDF, JPG or PNG" in _error(response)


def test_oversized_request_is_refused_before_reading(client):
    response = _upload(client, b"\0" * (uploads.MAX_REQUEST_BYTES + 1))

    assert response.status_code == 413
    assert "over 4 MB" in _error(response)


def test_huge_image_dimensions_are_rejected_without_decoding():
    with pytest.raises(uploads.UploadRejected, match="too large"):
        uploads.check_upload(_png(7000, 7000))


def test_missing_file_gets_a_clear_message(client):
    response = client.post(URL, files={"unrelated": ("a", b"b")})

    assert response.status_code == 400
    assert "choose a file" in _error(response)


def test_largest_allowed_upload_is_never_written_to_disk(client, monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("an upload was written to a temp file")

    monkeypatch.setattr(tempfile, "TemporaryFile", fail)
    monkeypatch.setattr(tempfile, "NamedTemporaryFile", fail)
    content = _png(padding=uploads.MAX_FILE_BYTES - len(_png()))
    assert len(content) == uploads.MAX_FILE_BYTES

    response = _upload(client, content, "large.png", "image/png")

    assert response.status_code == 200
