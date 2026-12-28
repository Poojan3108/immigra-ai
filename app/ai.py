"""The only module that calls the AI provider, so the provider can be replaced here (D2).

Groq's Zero Data Retention must stay on in its Data Controls. Error details aren't passed on,
because they can quote what was sent.
"""
import base64
import json
import time

import httpx

from app.config import settings

CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
# A preview model, which Groq lists for evaluation only. P1.10 decides what production uses.
VISION_MODEL = "qwen/qwen3.8-27b"
# A production model, used for written answers.
TEXT_MODEL = "openai/gpt-oss-120b"
MAX_RETRY_WAIT_SECONDS = 15
# Groq's limit for this model.
MAX_IMAGES_PER_REQUEST = 3


class AIUnavailable(Exception):
    """The provider couldn't be reached, refused the request or returned something unusable."""


def text_json(prompt: str, max_tokens: int = 3000) -> dict:
    body = {
        "model": TEXT_MODEL,
        "temperature": 0,
        # The model reasons before replying, and that counts against max_tokens. Low effort leaves
        # room for the reply itself while keeping the whole request within Groq's per-minute limit.
        "reasoning_effort": "low",
        "max_completion_tokens": max_tokens,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "user", "content": prompt}],
    }
    return _post_json(body)


def vision_json(prompt: str, jpegs: list[bytes]) -> dict:
    images = [
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")}}
        for jpeg in jpegs
    ]
    return _post_json({
        "model": VISION_MODEL,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "user",
                "content": [{"type": "text", "text": prompt}, *images],
            }
        ],
    })


def _post_json(body: dict) -> dict:
    if not settings.groq_api_key:
        raise AIUnavailable
    headers = {"Authorization": f"Bearer {settings.groq_api_key.get_secret_value()}"}
    try:
        response = httpx.post(CHAT_URL, headers=headers, json=body, timeout=45)
        # A short per-minute limit clears quickly, so it's worth one wait. A longer wait isn't.
        if response.status_code == 429:
            wait = response.headers.get("retry-after", "")
            if wait.isdigit() and int(wait) <= MAX_RETRY_WAIT_SECONDS:
                time.sleep(int(wait))
                response = httpx.post(CHAT_URL, headers=headers, json=body, timeout=45)
        response.raise_for_status()
        result = json.loads(response.json()["choices"][0]["message"]["content"])
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        raise AIUnavailable from None
    if not isinstance(result, dict):
        raise AIUnavailable
    return result
