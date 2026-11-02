import logging
import os
import socket
import subprocess
import sys
import time

import httpx

from app.logging_config import PrivacyFilter, redact

PRIVATE_VALUES = [
    "person@example.com",
    "N0012345678",
    "private-value-xyz",
    "my-secret-password",
]


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_real_server_logs_contain_no_private_values(tmp_path):
    port = _free_port()
    log_path = tmp_path / "server.log"
    # An unreachable Supabase address keeps this test from touching the real service.
    env = {
        **os.environ,
        "PYTHONUNBUFFERED": "1",
        "SUPABASE_URL": "http://127.0.0.1:1",
        "SUPABASE_ANON_KEY": "test-key",
    }
    with open(log_path, "w", encoding="utf-8") as log_file:
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "tests.log_probe_app:app", "--port", str(port)],
            stdout=log_file,
            stderr=subprocess.STDOUT,
            env=env,
        )
        try:
            base = f"http://127.0.0.1:{port}"
            for _ in range(50):
                try:
                    httpx.get(f"{base}/health", timeout=1)
                    break
                except httpx.HTTPError:
                    time.sleep(0.2)

            boom = httpx.get(f"{base}/boom", timeout=5)
            login = httpx.post(
                f"{base}/login",
                data={"email": "person@example.com", "password": "my-secret-password"},
                timeout=10,
            )
            query = httpx.get(f"{base}/login?email=person@example.com", timeout=5)
        finally:
            server.terminate()
            server.wait(timeout=10)

    assert boom.status_code == 500
    assert "private-value-xyz" not in boom.text
    assert login.status_code == 400
    assert query.status_code == 200

    logs = log_path.read_text(encoding="utf-8")
    # Proves the logs were captured, so the checks below aren't passing on an empty file.
    assert "RuntimeError" in logs
    assert "/boom" in logs
    assert "GET /login" in logs
    assert "POST /login" in logs
    # Access lines start with a dash where the client's address would be.
    assert '- - "POST /login' in logs
    for value in PRIVATE_VALUES:
        assert value not in logs


def test_redact_covers_identifiers_and_credentials():
    text = (
        "person@example.com N0012345678 A123456789 EAC2190012345 "
        "Bearer abc123 eyJhbGci.eyJzdWIi.signature sb_secret_abc "
        "postgresql://user:pass@host/db gsk_abc123"
    )

    assert set(redact(text).split()) == {"[redacted]"}


def test_filter_drops_exception_messages_and_keeps_the_type():
    try:
        raise ValueError("private-value-xyz")
    except ValueError:
        record = logging.LogRecord("app", logging.ERROR, __file__, 1, "failed", None, sys.exc_info())

    assert PrivacyFilter().filter(record) is True
    assert record.exc_info is None
    assert record.getMessage() == "failed (ValueError)"
