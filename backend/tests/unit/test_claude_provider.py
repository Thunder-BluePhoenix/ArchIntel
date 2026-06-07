"""Unit tests for ClaudeProvider with a faked anthropic SDK client (no network/key).

Verifies response parsing, usage extraction, streaming, and error mapping by injecting a
fake client into the provider (bypassing the lazy real-SDK construction).
"""

from __future__ import annotations

import pytest

from archintel.core.providers.base import (
    NonRetryableProviderError,
)
from archintel.core.providers.claude import ClaudeProvider


# ── fakes mirroring the anthropic SDK response shape ──
class _Block:
    def __init__(self, text: str) -> None:
        self.type = "text"
        self.text = text


class _Usage:
    def __init__(self, i: int, o: int) -> None:
        self.input_tokens = i
        self.output_tokens = o


class _Resp:
    def __init__(self, text: str) -> None:
        self.content = [_Block(text)]
        self.usage = _Usage(11, 7)
        self.stop_reason = "end_turn"


class _Messages:
    def __init__(self, captured: dict, raise_exc: Exception | None = None) -> None:
        self._captured = captured
        self._raise = raise_exc

    def create(self, **kwargs):
        if self._raise:
            raise self._raise
        self._captured.update(kwargs)
        return _Resp("Routing is handled by dispatch_request.")

    def stream(self, **kwargs):  # context manager
        captured = self._captured
        captured.update(kwargs)

        class _Stream:
            text_stream = ["Routing ", "is ", "handled."]

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def get_final_message(self):
                return _Resp("Routing is handled.")

        return _Stream()


class _FakeClient:
    def __init__(self, captured: dict, raise_exc: Exception | None = None) -> None:
        self.messages = _Messages(captured, raise_exc)


def _provider(captured: dict, raise_exc: Exception | None = None) -> ClaudeProvider:
    p = ClaudeProvider(api_key="test", model="claude-opus-4-8")
    p._client = _FakeClient(captured, raise_exc)  # inject fake; bypasses real SDK
    return p


def test_complete_parses_text_and_usage():
    captured: dict = {}
    p = _provider(captured)
    completion = p.complete([{"role": "user", "content": "how does routing work"}],
                            system="be precise")
    assert completion.provider == "claude"
    assert completion.model == "claude-opus-4-8"
    assert "dispatch_request" in completion.text
    assert completion.usage == {"prompt_tokens": 11, "completion_tokens": 7}
    assert completion.stop_reason == "end_turn"
    # system + messages forwarded
    assert captured["system"] == "be precise"
    assert captured["messages"][0]["content"] == "how does routing work"


def test_missing_key_raises_nonretryable():
    p = ClaudeProvider(api_key="", model="claude-opus-4-8")  # no injected client
    with pytest.raises(NonRetryableProviderError):
        p.complete([{"role": "user", "content": "q"}])


def test_generic_sdk_error_maps_to_nonretryable():
    p = _provider({}, raise_exc=ValueError("boom"))
    with pytest.raises(NonRetryableProviderError):
        p.complete([{"role": "user", "content": "q"}])


async def test_stream_yields_deltas_then_done():
    captured: dict = {}
    p = _provider(captured)
    deltas: list[str] = []
    done_usage = None
    async for chunk in p.stream([{"role": "user", "content": "q"}], system="s"):
        if chunk.delta:
            deltas.append(chunk.delta)
        if chunk.done:
            done_usage = chunk.usage
    assert "".join(deltas) == "Routing is handled."
    assert done_usage == {"prompt_tokens": 11, "completion_tokens": 7}


def test_capabilities():
    caps = ClaudeProvider("test").capabilities()
    assert caps.streaming is True
    assert caps.context_window >= 100_000
