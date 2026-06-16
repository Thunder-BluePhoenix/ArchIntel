"""Application configuration (env-driven Pydantic Settings).

Every key here must have a matching entry in `.env.example` (docs/23 §23.8) — the
cross-cutting checklist (`.env.example matches config.py`) depends on it.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration, loaded from environment / .env."""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # ── LLM ──
    anthropic_api_key: str = ""
    llm_provider: str = "claude"
    claude_model: str = "claude-opus-4-8"
    # Groq (OpenAI-compatible) — added for testing/dev (no Anthropic key required).
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    # Gemini (Google) — cloud fallback (docs/02 §2.5 chain).
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"
    # Ollama — local/offline last resort (no key; runs against a local daemon).
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1"
    # Fallback chain: comma-separated provider names tried in order (docs/02 §2.5, docs/26 §3).
    # Empty ⇒ just use `llm_provider`. Each hop advances only on a *retryable* failure.
    llm_fallback_chain: str = ""

    # ── Agent loop (doc 31) ──
    agent_llm_provider: str = ""          # defaults to llm_provider when empty
    agent_anthropic_model: str = "claude-sonnet-4-6"
    agent_openai_model: str = "gpt-4o-mini"
    agent_openai_api_key: str = ""
    agent_ollama_model: str = "llama3.2"
    agent_max_rounds: int = 8
    agent_cost_cap_usd: float = 0.50      # per-run hard stop

    # ── Embeddings ──
    embedding_provider: str = "local"
    embedding_model: str = "hash-bow-512"
    embedding_dim: int = 512

    # ── Ports ──
    backend_port: int = 8000
    web_port: int = 3000
    chroma_port: int = 8001

    # ── Local state ──
    chroma_persist_dir: str = "./.archintel/chroma"
    sqlite_path: str = "./.archintel/archintel.db"
    repo_cache_dir: str = "./.archintel/repos"

    # ── Ingestion limits ──
    max_files_per_repo: int = 20_000
    max_repo_bytes: int = 524_288_000
    max_file_bytes: int = 1_048_576
    chunk_window_lines: int = 50
    clone_timeout_s: int = 300

    # ── GitHub ──
    github_token: str = ""
    # ── Webhooks (docs/18) ──
    github_webhook_secret: str = ""   # HMAC-SHA256 secret; required to accept signed pushes

    # ── Retrieval ──
    default_top_k: int = 12

    # ── SynapseOS memory module (docs/22) ──
    synapseos_mode: bool = False        # pin local providers + zero external calls (docs/22 §22.6)
    episodic_memory_enabled: bool = True  # store/recall past Q&A per repo (docs/22 §22.4)
    ollama_code_model: str = "qwen2.5-coder"  # local code model used in SynapseOS mode

    # ── Cost tracking + caps (docs/20) ──
    user_id: str = "local"                 # owner attribution (single value until Phase 7 auth)
    max_index_cost_usd: float = 5.00       # reject an index whose estimated cost exceeds this
    max_user_monthly_usd: float = 50.00    # block once a user's monthly spend exceeds this
    cost_warn_fraction: float = 0.80       # warn at 80% of a cap
    cost_caps_enabled: bool = False        # off by default (local/single-user pays their own bill)

    # ── Security (docs/14) ──
    archintel_secret_key: str = ""          # AES master key for per-repo secret encryption
    webhook_ip_allowlist: str = ""          # comma-separated IPs/CIDRs; empty = disabled

    # ── Health notifications (docs/18 §18.4) ──
    notify_webhook_url: str = ""            # Slack/Discord incoming webhook URL
    health_notify_delta: float = 5.0        # min point drop/rise to trigger notification

    # ── Embedding-hole detection (docs/09 §9.3) ──
    hole_hard_threshold: float = 0.30       # below this → likely_absent
    hole_soft_threshold: float = 0.42       # below this + flat → underdeveloped
    hole_flatness_eps: float = 0.05         # max(best−mean) below which neighborhood is "flat"

    # ── Logging ──
    log_level: str = "info"


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance (one per process)."""
    return Settings()
