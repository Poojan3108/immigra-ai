import json
import time
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import ai, auth, document_reader, profile, uploads
from app.main import ACCESS_COOKIE, app

SAMPLES = Path(__file__).parent / "samples"
MANIFEST = json.loads((SAMPLES / "manifest.json").read_text(encoding="utf-8"))
URL = "/documents/upload"
# Groq's current plan allows 8,000 tokens a minute, and each call here uses about 2,500.
SECONDS_BETWEEN_GROQ_CALLS = 21


def _checked(name: str) -> uploads.CheckedDocument:
    return uploads.check_upload((SAMPLES / name).read_bytes())


def _expected_type(sample: dict) -> str:
    known = sample["type"] in document_reader.DOCUMENT_TYPES
    return sample["type"] if known else document_reader.OTHER


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(auth, "get_user", lambda token: auth.User("user-1", "person@example.com"))
    monkeypatch.setattr(document_reader, "extract_fields", lambda document, document_type: {})
    monkeypatch.setattr(profile, "current_fields", lambda user_id, document_type: {})
    client = TestClient(app, follow_redirects=False)
    client.cookies.set(ACCESS_COOKIE, "good-access")
    return client


def _upload(client, data=None):
    content = (SAMPLES / "ead.pdf").read_bytes()
    return client.post(URL, data=data, files={"document": ("a.pdf", content, "application/pdf")})


@pytest.mark.parametrize("name", ["ead.pdf", "ead_scan.pdf", "ead.png"])
def test_first_page_becomes_a_small_jpeg(name):
    image = Image.open(BytesIO(document_reader.first_page_jpeg(_checked(name))))

    assert image.format == "JPEG"
    assert max(image.size) <= document_reader.MAX_IMAGE_SIDE


@pytest.mark.parametrize(
    "reply",
    [{"document_type": "Passport number X0000002"}, {"document_type": "Unknown"}, {"document_type": ["I-20"]}, {}],
    ids=["free-text", "unknown", "wrong-shape", "empty"],
)
def test_replies_outside_the_fixed_list_are_dropped(monkeypatch, reply):
    monkeypatch.setattr(ai, "vision_json", lambda prompt, jpeg: reply)

    assert document_reader.detect_type(_checked("ead.pdf")) is None


def test_provider_failure_means_the_user_chooses(monkeypatch):
    def unavailable(prompt, jpeg):
        raise ai.AIUnavailable

    monkeypatch.setattr(ai, "vision_json", unavailable)

    assert document_reader.detect_type(_checked("ead.pdf")) is None


def test_detected_type_is_shown(client, monkeypatch):
    monkeypatch.setattr(document_reader, "detect_type", lambda document: "EAD")

    response = _upload(client)

    assert "<strong>EAD</strong>" in response.text


def test_user_is_asked_to_choose_when_detection_fails(client, monkeypatch):
    monkeypatch.setattr(document_reader, "detect_type", lambda document: None)

    assert "Please choose the type" in _upload(client).text


def test_users_choice_skips_the_provider(client, monkeypatch):
    def fail(document):
        raise AssertionError("the document was sent to the provider")

    monkeypatch.setattr(document_reader, "detect_type", fail)

    response = _upload(client, data={"document_type": "Passport"})

    assert "<strong>Passport</strong> (your choice)" in response.text


def test_made_up_choice_is_ignored(client, monkeypatch):
    monkeypatch.setattr(document_reader, "detect_type", lambda document: "EAD")

    response = _upload(client, data={"document_type": "<script>alert(1)</script>"})

    assert "<strong>EAD</strong>" in response.text
    assert "alert(1)" not in response.text


@pytest.mark.integration
@pytest.mark.parametrize(
    ("name", "expected"),
    [(name, _expected_type(sample)) for sample in MANIFEST for name in sample["files"]],
    ids=lambda value: value if value.endswith((".pdf", ".png")) else "",
)
def test_groq_identifies_every_fake_sample(name, expected):
    time.sleep(SECONDS_BETWEEN_GROQ_CALLS)
    assert document_reader.detect_type(_checked(name)) == expected
