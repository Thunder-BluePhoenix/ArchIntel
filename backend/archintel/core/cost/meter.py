"""CostMeter (docs/20 §20.3.2): record a cost event for every metered call + enforce caps.

Call-site metering (chat orchestrator + ingestion pipeline) records LLM and embedding spend
with the repo/operation context the provider itself doesn't have. Caps are checked before
incurring cost and raise `CostCapError` (→ 429).
"""

from __future__ import annotations

from archintel.core.cost.pricing import estimate_cost_usd, rate
from archintel.core.models.provider import Completion
from archintel.core.store.coststore import CostEvent, CostStore

# rough token estimate for embedding text (chars/4) when the embedder reports no usage
_CHARS_PER_TOKEN = 4


class CostCapError(Exception):
    """Raised when an operation would exceed a configured cost cap (→ 429)."""


class CostMeter:
    """Records cost events + enforces caps. Holds config knobs from Settings."""

    def __init__(
        self,
        store: CostStore,
        *,
        user_id: str = "local",
        max_index_cost_usd: float = 5.0,
        max_user_monthly_usd: float = 50.0,
        caps_enabled: bool = False,
    ) -> None:
        self._store = store
        self._user = user_id
        self._max_index = max_index_cost_usd
        self._max_month = max_user_monthly_usd
        self._caps = caps_enabled

    # ── recording ──
    def record_llm(self, completion: Completion, *, repo_id: str | None, operation: str) -> float:
        """Record an LLM call's cost from its usage; returns estimated USD."""
        usage = completion.usage or {}
        cost, local = estimate_cost_usd(
            completion.provider, completion.model,
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
        )
        self._store.record(CostEvent(
            provider=completion.provider, model=completion.model, operation=operation,
            estimated_cost_usd=cost, local=local, repo_id=repo_id, user_id=self._user,
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
        ))
        return cost

    def record_embed(
        self, provider: str, model: str, *, repo_id: str | None, embed_tokens: int,
        operation: str = "index",
    ) -> float:
        """Record an embedding call's cost; returns estimated USD."""
        cost, local = estimate_cost_usd(provider, model, embed_tokens=embed_tokens)
        self._store.record(CostEvent(
            provider=provider, model=model, operation=operation, estimated_cost_usd=cost,
            local=local, repo_id=repo_id, user_id=self._user, embed_tokens=embed_tokens,
        ))
        return cost

    # ── caps (checked before incurring cost) ──
    def check_index_budget(self, embedder_name: str, estimated_tokens: int) -> None:
        """Reject an index whose estimated embedding cost exceeds the per-repo cap."""
        if not self._caps:
            return
        cost, _ = estimate_cost_usd("embedding", embedder_name, embed_tokens=estimated_tokens)
        if cost > self._max_index:
            raise CostCapError(
                f"estimated index cost ${cost:.2f} exceeds cap ${self._max_index:.2f}"
            )

    def check_user_budget(self) -> None:
        """Block once the user's trailing-30-day spend exceeds the monthly cap."""
        if not self._caps:
            return
        spent = self._store.user_month_total(self._user)
        if spent >= self._max_month:
            raise CostCapError(
                f"monthly spend ${spent:.2f} has reached the cap ${self._max_month:.2f}"
            )

    @staticmethod
    def estimate_tokens(texts: list[str]) -> int:
        return sum(len(t) for t in texts) // _CHARS_PER_TOKEN

    @staticmethod
    def is_local(provider: str, model: str) -> bool:
        return rate(provider, model)[2]
