"""Raw documents live only in memory, so these prove no copy reaches the disk in any outcome."""
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

SAMPLES = Path(__file__).parent / "samples"
PROJECT = Path(__file__).parent.parent
# Fake private text in the sample, used to look for copies of it on disk.
MARKER = b"Sampleland"


@pytest.fixture
def server(tmp_path):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    temp_dir = tmp_path / "temp"
    temp_dir.mkdir()
    log = tmp_path / "temp_files.log"
    log.touch()
    env = {
        **os.environ,
        "TMP": str(temp_dir),
        "TEMP": str(temp_dir),
        "TMPDIR": str(temp_dir),
        "PROBE_LOG": str(log),
    }
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "tests.upload_probe_app:app", "--port", str(port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
    )
    client = httpx.Client(base_url=f"http://127.0.0.1:{port}", cookies={"access_token": "x"}, timeout=20)
    try:
        for _ in range(50):
            try:
                client.get("/health")
                break
            except httpx.HTTPError:
                time.sleep(0.2)
        yield client, port, temp_dir, log
    finally:
        client.close()
        process.terminate()
        process.wait(timeout=10)


def _assert_nothing_left(temp_dir: Path, log: Path) -> None:
    assert list(temp_dir.iterdir()) == []
    assert log.read_text(encoding="utf-8") == ""


def _upload(client, document_type):
    content = (SAMPLES / "passport_day_first.pdf").read_bytes()
    return client.post(
        "/documents/upload",
        data={"document_type": document_type},
        files={"document": ("a.pdf", content, "application/pdf")},
    )


def test_successful_read_leaves_nothing_on_disk(server):
    client, _, temp_dir, log = server

    response = _upload(client, "Passport")

    assert 'value="2031-02-03"' in response.text
    _assert_nothing_left(temp_dir, log)


def test_failed_read_leaves_nothing_on_disk(server):
    client, _, temp_dir, log = server

    response = _upload(client, "Visa")

    assert "couldn't read your document" in response.text
    _assert_nothing_left(temp_dir, log)


def test_rejected_file_leaves_nothing_on_disk(server):
    client, _, temp_dir, log = server

    response = client.post("/documents/upload", files={"document": ("a.pdf", b"%PDF-1.7 broken " + MARKER)})

    assert response.status_code == 400
    _assert_nothing_left(temp_dir, log)


def test_abandoned_upload_leaves_nothing_on_disk_and_the_server_keeps_working(server):
    client, port, temp_dir, log = server
    head = (
        "POST /documents/upload HTTP/1.1\r\n"
        f"Host: 127.0.0.1:{port}\r\n"
        "Cookie: access_token=x\r\n"
        "Content-Type: multipart/form-data; boundary=probe\r\n"
        "Content-Length: 3000000\r\n\r\n"
        '--probe\r\nContent-Disposition: form-data; name="document"; filename="a.pdf"\r\n\r\n'
    ).encode()

    # A large part is sent, then the connection drops before the upload is complete.
    with socket.create_connection(("127.0.0.1", port), timeout=10) as connection:
        connection.sendall(head + MARKER + b"\0" * 2_000_000)
    time.sleep(1)

    assert client.get("/health").status_code == 200
    _assert_nothing_left(temp_dir, log)


def test_saved_fields_table_has_no_place_for_a_raw_file():
    migrations = "".join(path.read_text(encoding="utf-8") for path in (PROJECT / "db" / "migrations").glob("*.sql"))

    assert "bytea" not in migrations.lower()
    assert "storage." not in migrations.lower()
    assert not (PROJECT / "uploads").exists()


def test_app_code_never_writes_files():
    code = "".join(path.read_text(encoding="utf-8") for path in (PROJECT / "app").glob("*.py"))

    # The built-in open() only. Image.open reads from an in-memory buffer here.
    assert re.search(r"(?<![.\w])open\(", code) is None
    for forbidden in (".write_bytes", ".write_text", ".save(\"", "NamedTemporaryFile", "supabase.storage"):
        assert forbidden not in code, forbidden
