"""Unit tests for cost pricing, store, and meter/caps (docs/20)."""

from __future__ import annotations

import pytest

from archintel.core.cost.meter import CostCapError, CostMeter
from archintel.core.cost.pricing import estimate_cost_usd, rate
from archintel.core.models.provider import Completion
from archintel.core.store.coststore import CostStore


def test_pricing_known_model():
    inp, out, local = rate("claude", "claude-opus-4-8")
    assert inp == 15.0 and out == 75.0 and local is False


def test_pricing_wildcard_and_local():
    _, _, local = rate("ollama", "anything")
    assert local is True
    _, _, hash_local = rate("embedding", "hash-bow-512")
    assert hash_local is True


def test_estimate_cost():
    cost, local = estimate_cost_usd(
        "claude", "claude-opus-4-8", prompt_tokens=1_000_000, completion_tokens=0
    )
    assert cost == 15.0 and local is False
    cost0, local0 = estimate_cost_usd("embedding", "hash-bow-512", embed_tokens=1_000_000)
    assert cost0 == 0.0 and local0 is True


def test_meter_records_llm_and_embed(tmp_path):
    store = CostStore(str(tmp_path / "c.db"))
    meter = CostMeter(store, user_id="u1")
    comp = Completion(text="x", model="claude-opus-4-8", provider="claude",
                      usage={"prompt_tokens": 2_000_000, "completion_tokens": 0})
    cost = meter.record_llm(comp, repo_id="r1", operation="chat")
    assert cost == 30.0
    meter.record_embed("embedding", "voyage-code-3", repo_id="r1", embed_tokens=1_000_000)
    rep = store.repo_report("r1")
    assert rep["total_usd"] == pytest.approx(30.12, abs=1e-3)
    assert rep["index_cost_usd"] == pytest.approx(0.12, abs=1e-6)
    assert {k for k, _, _ in rep["by_operation"]} == {"chat", "index"}


def test_index_budget_cap(tmp_path):
    store = CostStore(str(tmp_path / "c.db"))
    meter = CostMeter(store, max_index_cost_usd=1.0, caps_enabled=True)
    # voyage-code-3 @ $0.12/1M; 100M tokens → $12 > $1 cap
    with pytest.raises(CostCapError):
        meter.check_index_budget("voyage-code-3", 100_000_000)
    # local hash embedder is free → never trips
    meter.check_index_budget("hash-bow-512", 100_000_000)


def test_caps_disabled_by_default(tmp_path):
    store = CostStore(str(tmp_path / "c.db"))
    meter = CostMeter(store, max_index_cost_usd=0.0, caps_enabled=False)
    meter.check_index_budget("voyage-code-3", 100_000_000)  # no raise when caps off


def test_user_monthly_cap(tmp_path):
    store = CostStore(str(tmp_path / "c.db"))
    meter = CostMeter(store, user_id="u1", max_user_monthly_usd=10.0, caps_enabled=True)
    comp = Completion(text="x", model="claude-opus-4-8", provider="claude",
                      usage={"prompt_tokens": 1_000_000, "completion_tokens": 0})  # $15
    meter.record_llm(comp, repo_id="r1", operation="chat")
    with pytest.raises(CostCapError):
        meter.check_user_budget()
