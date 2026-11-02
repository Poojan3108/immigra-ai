"""The real app with login and the AI stubbed, and every temp file creation recorded, for test_raw_file_deletion."""
import os
import tempfile

from app import ai, auth, profile
from app.main import app  # noqa: F401

LOG = os.environ["PROBE_LOG"]


def _recording(original):
    def wrapper(*args, **kwargs):
        with open(LOG, "a", encoding="utf-8") as log:
            log.write(f"temp file created by {original.__name__}\n")
        return original(*args, **kwargs)

    return wrapper


for name in ("TemporaryFile", "NamedTemporaryFile", "mkstemp", "mkdtemp"):
    setattr(tempfile, name, _recording(getattr(tempfile, name)))


def _fake_ai(prompt, jpegs):
    # A Visa upload stands in for a failed read, and anything else for a successful one.
    if "visa_expiry" in prompt:
        raise ai.AIUnavailable
    return {"passport_expiry": "2031-02-03"}


ai.vision_json = _fake_ai
auth.get_user = lambda token: auth.User("user-1", "person@example.com")
profile.current_fields = lambda user_id, document_type: {}
