"""Pricing resolution + cost estimation (docs/20 §20.2).

Loads the versioned pricing table from config/pricing.yaml; falls back to a built-in copy
if the file or PyYAML is unavailable, so cost always resolves. `estimate_cost_usd` is
computed at event time and stored, so later price changes don't rewrite history (docs/20).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

# Built-in fallback (kept in sync with config/pricing.yaml). USD per 1M tokens.
_FALLBACK: list[dict] = [
    {"provider": "claude", "model": "claude-opus-4-8", "input_per_1m": 15.0, "output_per_1m": 75.0},
    {"provider": "claude", "model": "claude-sonnet", "input_per_1m": 3.0, "output_per_1m": 15.0},
    {"provider": "claude", "model": "claude-haiku", "input_per_1m": 0.8, "output_per_1m": 4.0},
    {"provider": "groq", "model": "llama-3.3-70b-versatile", "input_per_1m": 0.59,
     "output_per_1m": 0.79},
    {"provider": "groq", "model": "*", "input_per_1m": 0.30, "output_per_1m": 0.60},
    {"provider": "ollama", "model": "*", "input_per_1m": 0.0, "output_per_1m": 0.0, "local": True},
    {"provider": "embedding", "model": "voyage-code-3", "input_per_1m": 0.12, "output_per_1m": 0.0},
    {"provider": "embedding", "model": "all-MiniLM-L6-v2", "input_per_1m": 0.0,
     "output_per_1m": 0.0, "local": True},
    {"provider": "embedding", "model": "hash-bow-512", "input_per_1m": 0.0, "output_per_1m": 0.0,
     "local": True},
]

_PRICING_PATH = Path(__file__).resolve().parents[4] / "config" / "pricing.yaml"


@lru_cache
def _table() -> list[dict]:
    """Return the pricing rows (yaml file if available, else the built-in fallback)."""
    try:
        import yaml  # type: ignore[import-untyped]

        if _PRICING_PATH.is_file():
            data = yaml.safe_load(_PRICING_PATH.read_text())
            rows = data.get("models") if isinstance(data, dict) else None
            if rows:
                return rows
    except Exception:  # noqa: BLE001 - any load failure → fallback
        pass
    return _FALLBACK


def _lookup(provider: str, model: str) -> dict | None:
    rows = _table()
    exact = [r for r in rows if r["provider"] == provider and r["model"] == model]
    if exact:
        return exact[0]
    wild = [r for r in rows if r["provider"] == provider and r["model"] == "*"]
    return wild[0] if wild else None


def rate(provider: str, model: str) -> tuple[float, float, bool]:
    """Return (input_per_1m, output_per_1m, is_local) for a provider/model."""
    row = _lookup(provider, model)
    if row is None:
        return 0.0, 0.0, False
    return (
        float(row.get("input_per_1m", 0.0)),
        float(row.get("output_per_1m", 0.0)),
        bool(row.get("local", False)),
    )


def estimate_cost_usd(
    provider: str, model: str, *, prompt_tokens: int = 0, completion_tokens: int = 0,
    embed_tokens: int = 0,
) -> tuple[float, bool]:
    """Return (estimated_cost_usd, is_local). Embedding cost uses the input rate."""
    inp, out, local = rate(provider, model)
    input_toks = prompt_tokens + embed_tokens
    cost = (input_toks / 1e6) * inp + (completion_tokens / 1e6) * out
    return round(cost, 6), local
