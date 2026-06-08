"""Unit tests for provider factory wiring (Phase 7)."""

from __future__ import annotations

import pytest

from archintel.config import Settings
from archintel.core.providers.factory import build_llm, build_one_llm
from archintel.core.providers.fallback import FallbackLLMProvider


def test_build_one_llm_each_provider():
    s = Settings()
    assert build_one_llm("claude", s).name == "claude"
    assert build_one_llm("groq", s).name == "groq"
    assert build_one_llm("gemini", s).name == "gemini"
    assert build_one_llm("ollama", s).name == "ollama"


def test_build_one_llm_unknown():
    with pytest.raises(ValueError, match="Unsupported"):
        build_one_llm("bogus", Settings())


def test_build_llm_single_when_no_chain():
    s = Settings(llm_provider="groq", llm_fallback_chain="")
    assert build_llm(s).name == "groq"


def test_build_llm_chain():
    s = Settings(llm_fallback_chain="claude, gemini , ollama")
    llm = build_llm(s)
    assert isinstance(llm, FallbackLLMProvider)
    assert llm.chain == ["claude", "gemini", "ollama"]
