"""Unit tests for GroqProvider using a mocked httpx transport (no network/key)."""

from __future__ import annotations

import httpx
import pytest

from archintel.core.providers.base import (
    NonRetryableProviderError,
    RetryableProviderError,
)
from archintel.core.providers.groq import GroqProvider


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_complete_parses_openai_response():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        body = request.read().decode().replace(" ", "")
        assert '"stream":false' in body
        assert "Authorization" in request.headers
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"content": "Routing is handled by dispatch_request."},
                     "finish_reason": "stop"}
                ],
                "usage": {"prompt_tokens": 42, "completion_tokens": 9},
            },
        )

    provider = GroqProvider("gsk_test", "llama-3.3-70b-versatile", client=_client(handler))
    completion = provider.complete(
        [{"role": "user", "content": "how does routing work"}], system="be precise"
    )
    assert completion.provider == "groq"
    assert "dispatch_request" in completion.text
    assert completion.usage == {"prompt_tokens": 42, "completion_tokens": 9}
    assert completion.stop_reason == "stop"


def test_system_prompt_is_prepended_as_message():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        captured["messages"] = json.loads(request.read())["messages"]
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}], "usage": {}})

    provider = GroqProvider("gsk_test", client=_client(handler))
    provider.complete([{"role": "user", "content": "q"}], system="SYS")
    assert captured["messages"][0] == {"role": "system", "content": "SYS"}
    assert captured["messages"][1] == {"role": "user", "content": "q"}


def test_rate_limit_maps_to_retryable():
    provider = GroqProvider(
        "gsk_test",
        client=_client(lambda req: httpx.Response(429, text="rate limited")),
    )
    with pytest.raises(RetryableProviderError):
        provider.complete([{"role": "user", "content": "q"}])


def test_auth_error_maps_to_nonretryable():
    provider = GroqProvider(
        "gsk_test",
        client=_client(lambda req: httpx.Response(401, text="invalid api key")),
    )
    with pytest.raises(NonRetryableProviderError):
        provider.complete([{"role": "user", "content": "q"}])


def test_missing_key_raises_nonretryable():
    provider = GroqProvider("", client=_client(lambda req: httpx.Response(200, json={})))
    with pytest.raises(NonRetryableProviderError):
        provider.complete([{"role": "user", "content": "q"}])


def test_capabilities():
    caps = GroqProvider("gsk_test").capabilities()
    assert caps.streaming is True
    assert caps.context_window >= 100_000
