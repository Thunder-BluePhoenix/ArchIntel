"""Unit tests for the LLM fallback chain (docs/02 §2.5, Phase 7)."""

from __future__ import annotations

import pytest

from archintel.core.models.provider import (
    Completion,
    CompletionChunk,
    ProviderCapabilities,
)
from archintel.core.providers.base import (
    NonRetryableProviderError,
    RetryableProviderError,
)
from archintel.core.providers.fallback import FallbackLLMProvider


class FakeProvider:
    def __init__(self, name, *, fail=None, model="m"):
        self.name = name
        self._model = model
        self._fail = fail  # an exception to raise, or None to succeed

    def complete(self, messages, **kw) -> Completion:
        if self._fail:
            raise self._fail
        return Completion(text=f"hi from {self.name}", model=self._model, provider=self.name)

    async def stream(self, messages, **kw):
        if self._fail:
            raise self._fail
        yield CompletionChunk(delta=f"hi from {self.name}", done=False)
        yield CompletionChunk(delta="", done=True, usage={"prompt_tokens": 1})

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(streaming=True, context_window=1000, max_output_tokens=100)


def test_complete_uses_primary_when_ok():
    chain = FallbackLLMProvider([FakeProvider("a"), FakeProvider("b")])
    out = chain.complete([{"role": "user", "content": "x"}])
    assert out.provider == "a"
    assert chain.name == "a"


def test_complete_advances_on_retryable():
    chain = FallbackLLMProvider([
        FakeProvider("a", fail=RetryableProviderError("timeout")),
        FakeProvider("b"),
    ])
    out = chain.complete([{"role": "user", "content": "x"}])
    assert out.provider == "b"
    assert chain.name == "b"  # reports who actually answered


def test_complete_advances_on_nonretryable_too():
    # cross-provider, a hard failure of A (e.g. missing key) is still a reason to try B
    chain = FallbackLLMProvider([
        FakeProvider("a", fail=NonRetryableProviderError("no key")),
        FakeProvider("b"),
    ])
    assert chain.complete([{"role": "user", "content": "x"}]).provider == "b"


def test_complete_raises_when_all_fail():
    chain = FallbackLLMProvider([
        FakeProvider("a", fail=RetryableProviderError("a down")),
        FakeProvider("b", fail=RetryableProviderError("b down")),
    ])
    with pytest.raises(RetryableProviderError, match="b down"):
        chain.complete([{"role": "user", "content": "x"}])


@pytest.mark.asyncio
async def test_stream_falls_back_before_first_token():
    chain = FallbackLLMProvider([
        FakeProvider("a", fail=RetryableProviderError("down")),
        FakeProvider("b"),
    ])
    deltas = [c.delta async for c in chain.stream([{"role": "user", "content": "x"}]) if c.delta]
    assert deltas == ["hi from b"]
    assert chain.name == "b"


def test_chain_property_and_capabilities():
    chain = FallbackLLMProvider([FakeProvider("a"), FakeProvider("b"), FakeProvider("c")])
    assert chain.chain == ["a", "b", "c"]
    assert chain.capabilities().context_window == 1000  # primary's


def test_empty_chain_rejected():
    with pytest.raises(ValueError, match="at least one"):
        FallbackLLMProvider([])
