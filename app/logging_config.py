"""Logs must never hold document contents, profile values or credentials.

Rule for all code: log event names, IDs of non-personal things and error types, never user values.
The filter below is the safety net for what libraries log, such as database errors that quote rows.
"""
import logging
import re
import sys

REDACTED = "[redacted]"
_SENSITIVE_PATTERNS = [
    re.compile(pattern)
    for pattern in (
        r"[\w.+-]+@[\w-]+\.[\w.-]+",  # email address
        r"eyJ[\w-]+\.[\w-]+(\.[\w-]+)?",  # login token
        r"(?i)bearer\s+\S+",
        r"sb_(secret|publishable)_\S+",
        r"(?i)postgres(ql)?://\S+",
        r"\bgsk_\w+",  # Groq key
        r"\bN\d{10}\b",  # SEVIS ID
        r"\bA-?\d{8,9}\b",  # A-number
        r"\b[A-Z]{3}\d{10}\b",  # USCIS receipt number
    )
]


def redact(text: str) -> str:
    for pattern in _SENSITIVE_PATTERNS:
        text = pattern.sub(REDACTED, text)
    return text


class PrivacyFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if record.name == "uvicorn.access":
            # The access formatter needs its five values: client, method, path, version, status.
            client, method, path, version, status = record.args
            record.args = ("-", method, path.split("?", 1)[0], version, status)
            return True

        message = redact(record.getMessage())
        if record.exc_info and record.exc_info[0]:
            # Exception messages can quote user data, so only the type is kept.
            message = f"{message} ({record.exc_info[0].__name__})"
        record.msg = message
        record.args = None
        record.exc_info = None
        record.exc_text = None
        record.stack_info = None
        return True


def configure_logging() -> None:
    root = logging.getLogger()
    if not root.handlers:
        root.addHandler(logging.StreamHandler(sys.stderr))
    root.setLevel(logging.INFO)

    # These log full request URLs, which can contain user IDs.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    for name in ("", "uvicorn", "uvicorn.error", "uvicorn.access"):
        for handler in logging.getLogger(name).handlers:
            if not any(isinstance(existing, PrivacyFilter) for existing in handler.filters):
                handler.addFilter(PrivacyFilter())
