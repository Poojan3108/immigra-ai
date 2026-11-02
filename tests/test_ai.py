import httpx
import pytest
from pydantic import SecretStr

from app import ai

REQUEST = httpx.Request("POST", ai.CHAT_URL)


def _ok(content='{"document_type": "EAD"}'):
    return httpx.Response(200, request=REQUEST, json={"choices": [{"message": {"content": content}}]})


def _limited(wait):
    return httpx.Response(429, request=REQUEST, headers={"retry-after": wait}, json={"error": {}})


@pytest.fixture
def replies(monkeypatch):
    monkeypatch.setattr(ai.settings, "groq_api_key", SecretStr("test-key"))
    waits = []
    monkeypatch.setattr(ai.time, "sleep", waits.append)
    queue = []

    def fake_post(*args, **kwargs):
        return queue.pop(0)

    monkeypatch.setattr(ai.httpx, "post", fake_post)
    return queue, waits


def test_short_rate_limit_waits_and_retries_once(replies):
    queue, waits = replies
    queue.extend([_limited("6"), _ok()])

    assert ai.vision_json("prompt", [b"jpeg"]) == {"document_type": "EAD"}
    assert waits == [6]


def test_second_rate_limit_gives_up(replies):
    queue, waits = replies
    queue.extend([_limited("6"), _limited("6"), _ok()])

    with pytest.raises(ai.AIUnavailable):
        ai.vision_json("prompt", [b"jpeg"])
    assert waits == [6]


def test_long_rate_limit_gives_up_without_waiting(replies):
    queue, waits = replies
    queue.extend([_limited("600")])

    with pytest.raises(ai.AIUnavailable):
        ai.vision_json("prompt", [b"jpeg"])
    assert waits == []


@pytest.mark.parametrize("content", ["not json", "[1, 2]"], ids=["not-json", "not-an-object"])
def test_unusable_reply_counts_as_unavailable(replies, content):
    queue, _ = replies
    queue.append(_ok(content))

    with pytest.raises(ai.AIUnavailable):
        ai.vision_json("prompt", [b"jpeg"])


def test_provider_error_message_is_not_passed_on(replies):
    queue, _ = replies
    queue.append(httpx.Response(500, request=REQUEST, text="quoted private-value-xyz"))

    with pytest.raises(ai.AIUnavailable) as caught:
        ai.vision_json("prompt", [b"jpeg"])
    assert "private-value-xyz" not in str(caught.value)
    assert caught.value.__cause__ is None
