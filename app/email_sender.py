"""Sends email through one replaceable provider. Callers pass text that holds no personal details."""
import logging

import httpx

from app.config import settings

logger = logging.getLogger(__name__)
RESEND_URL = "https://api.resend.com/emails"


def send(to: str, subject: str, text: str) -> bool:
    """True when the provider accepted the message. Never logs the address or the text."""
    if settings.email_provider == "resend":
        if not settings.resend_api_key or not settings.email_from:
            logger.error("email_not_configured")
            return False
        try:
            response = httpx.post(
                RESEND_URL,
                headers={"Authorization": f"Bearer {settings.resend_api_key.get_secret_value()}"},
                json={"from": settings.email_from, "to": [to], "subject": subject, "text": text},
                timeout=20,
            )
        except httpx.HTTPError as error:
            logger.warning("email_send_failed: %s", type(error).__name__)
            return False
        if response.status_code >= 400:
            logger.warning("email_send_rejected: %s", response.status_code)
            return False
        return True
    # No provider chosen yet: nothing leaves the server, and nothing is marked as sent.
    logger.info("email_not_sent_no_provider")
    return False
