"""ArchIntelEngine — the single object every client (API, CLI, SynapseOS) talks to.

Framework-free (layering rule, docs/24 §6). Phase 0 exposes index / chat / status /
list. It wires the providers, stores, ingestion pipeline, retriever, and chat
orchestrator from a Settings object.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from archintel.config import Settings
from archintel.core.cost.meter import CostMeter
from archintel.core.graph.slice import build_slice
from archintel.core.graph.store import GraphStore
from archintel.core.health.report import build_health_report
from archintel.core.ingestion.cloner import Cloner
from archintel.core.ingestion.discovery import Discovery
from archintel.core.ingestion.pipeline import IngestionPipeline
from archintel.core.models.chat import ChatRequest, ChatResponse
from archintel.core.models.chunkview import ChunkView
from archintel.core.models.cost import CostBucket, CostSummary, RepoCostReport
from archintel.core.models.diff import DiffChatRequest, DiffChatResponse
from archintel.core.models.graph import GraphSlice
from archintel.core.models.health import HealthReport
from archintel.core.models.provider import ProviderInfo, ProvidersInfo
from archintel.core.models.repo import RepoRecord, RepoStatus
from archintel.core.providers.base import EmbeddingProvider, LLMProvider
from archintel.core.providers.factory import build_embedder, build_llm
from archintel.core.reasoning.chat import ChatOrchestrator
from archintel.core.retrieval.retriever import Retriever
from archintel.core.store.chroma import ChromaStore
from archintel.core.store.coststore import CostStore
from archintel.core.store.gapstore import GapPage, GapStore
from archintel.core.store.healthstore import HealthStore
from archintel.core.store.registry import RepoRegistry


class RepoNotFoundError(Exception):
    """Raised when a repo_id is unknown to the registry."""


class RepoNotReadyError(Exception):
    """Raised when a repo exists but is not yet READY."""


class ChunkNotFoundError(Exception):
    """Raised when a chunk_id is not present in a repo's collection."""


class ArchIntelEngine:
    """Top-level façade over ingestion + retrieval + reasoning."""

    def __init__(
        self,
        settings: Settings,
        *,
        llm: LLMProvider | None = None,
        embedder: EmbeddingProvider | None = None,
    ) -> None:
        self.settings = settings
        self.embedder = embedder or build_embedder(settings)
        self.llm = llm or build_llm(settings)

        self.registry = RepoRegistry(settings.sqlite_path)
        self.chroma = ChromaStore(settings.chroma_persist_dir)
        self.graph = GraphStore(settings.sqlite_path)
        self.gaps_store = GapStore(settings.sqlite_path)
        self.health_store = HealthStore(settings.sqlite_path)
        self.cost_store = CostStore(settings.sqlite_path)
        self.meter = CostMeter(
            self.cost_store, user_id=settings.user_id,
            max_index_cost_usd=settings.max_index_cost_usd,
            max_user_monthly_usd=settings.max_user_monthly_usd,
            caps_enabled=settings.cost_caps_enabled,
        )
        self._cloner = Cloner(
            settings.repo_cache_dir, settings.github_token, settings.clone_timeout_s
        )
        self._discovery = Discovery(settings.max_files_per_repo, settings.max_file_bytes)
        self.pipeline = IngestionPipeline(
            registry=self.registry,
            chroma=self.chroma,
            embedder=self.embedder,
            cloner=self._cloner,
            discovery=self._discovery,
            graph=self.graph,
            gaps=self.gaps_store,
            health=self.health_store,
            meter=self.meter,
            chunk_window_lines=settings.chunk_window_lines,
        )
        self._retriever = Retriever(self.chroma, self.embedder, self.graph)
        self._chat = ChatOrchestrator(
            self._retriever, self.llm, self.gaps_store,
            graph=self.graph, chroma=self.chroma, embedder=self.embedder, meter=self.meter,
        )

    # ── identity ──
    def repo_id_for(self, repo_url: str, ref: str | None = None) -> str:
        """Compute the deterministic repo_id for a URL (before indexing starts)."""
        return self.pipeline.repo_id_for(repo_url, ref)

    # ── indexing ──
    def index(
        self, repo_url: str, ref: str | None = None, force_reindex: bool = False
    ) -> RepoRecord:
        """Index a repo synchronously and return its final record.

        If already READY for the same (url, embedder) and not force_reindex, returns the
        existing record without re-work (idempotent reuse, exit criterion).
        """
        repo_id = self.repo_id_for(repo_url, ref)
        existing = self.registry.get(repo_id)
        if existing and existing.state.value == "ready" and not force_reindex:
            return existing
        return self.pipeline.run(repo_url, ref)

    def status(self, repo_id: str) -> RepoStatus:
        """Return live indexing status (enriched with graph/gap counts), or raise."""
        status = self.registry.get_status(repo_id)
        if status is None:
            raise RepoNotFoundError(repo_id)
        _, edge_count = self.graph.counts(repo_id)
        computed_at, gaps_sha = self.gaps_store.run_info(repo_id)
        status.edge_count = edge_count
        status.gap_count = self.gaps_store.count(repo_id)
        status.gaps_computed_at = computed_at
        status.gaps_commit_sha = gaps_sha
        status.index_cost_usd = self.cost_store.repo_index_cost(repo_id)
        return status

    # ── cost (docs/20 §20.4) ──
    @staticmethod
    def _buckets(rows: list[tuple[str, float, bool]]) -> list[CostBucket]:
        return [CostBucket(key=k, usd=usd, local=loc) for k, usd, loc in rows]

    def cost_summary(self) -> CostSummary:
        """Total spend with by-repo / by-provider / by-operation breakdowns."""
        s = self.cost_store.summary()
        return CostSummary(
            total_usd=s["total_usd"], period="all-time",
            by_repo=self._buckets(s["by_repo"]),
            by_provider=self._buckets(s["by_provider"]),
            by_operation=self._buckets(s["by_operation"]),
        )

    def cost_repo(self, repo_id: str) -> RepoCostReport:
        """Per-repo cost breakdown (raises if the repo is unknown)."""
        if self.registry.get(repo_id) is None:
            raise RepoNotFoundError(repo_id)
        r = self.cost_store.repo_report(repo_id)
        return RepoCostReport(
            repo_id=repo_id, total_usd=r["total_usd"], index_cost_usd=r["index_cost_usd"],
            by_operation=self._buckets(r["by_operation"]),
            embed_tokens=r["embed_tokens"], llm_prompt_tokens=r["llm_prompt_tokens"],
            llm_completion_tokens=r["llm_completion_tokens"],
        )

    def gaps(
        self,
        repo_id: str,
        *,
        family: str | None = None,
        gap_type: str | None = None,
        min_severity: str | None = None,
        path_prefix: str | None = None,
        chunk_id: str | None = None,
        sort: str = "score",
        limit: int = 50,
        offset: int = 0,
    ) -> GapPage:
        """Return ranked, filtered gaps for a READY repo (raises if not found/ready)."""
        self._require_ready(repo_id)
        return self.gaps_store.query(
            repo_id, family=family, gap_type=gap_type, min_severity=min_severity,
            path_prefix=path_prefix, chunk_id=chunk_id, sort=sort, limit=limit, offset=offset,
        )

    def health_report(self, repo_id: str) -> HealthReport:
        """Return the latest health score + trend + top draggers (docs/17 §17.5)."""
        self._require_ready(repo_id)
        return build_health_report(repo_id, self.health_store, self.gaps_store)

    def graph_slice(
        self,
        repo_id: str,
        *,
        level: str = "module",
        focus: str | None = None,
        depth: int = 2,
        direction: str = "both",
        max_nodes: int = 500,
        include_external: bool = False,
    ) -> GraphSlice:
        """Return a module- or symbol-level graph slice for visualization (docs/05 §5.6)."""
        self._require_ready(repo_id)
        return build_slice(
            self.graph, repo_id, level=level, focus=focus, depth=depth,
            direction=direction, max_nodes=max_nodes, include_external=include_external,
        )

    def list_indexed(self) -> list[RepoRecord]:
        """List all registered repos."""
        return self.registry.list_all()

    # ── providers (docs/05, Phase 7) ──
    def providers_info(self) -> ProvidersInfo:
        """Report the active provider(s) + every configurable LLM provider's capabilities."""
        from archintel.core.providers.factory import LLM_PROVIDERS, build_one_llm

        active = self.llm.chain if hasattr(self.llm, "chain") else [self.llm.name]
        configured = {
            "claude": bool(self.settings.anthropic_api_key),
            "groq": bool(self.settings.groq_api_key),
            "gemini": bool(self.settings.gemini_api_key),
            "ollama": True,  # local daemon; no key (reachability checked at call time)
        }
        infos: list[ProviderInfo] = []
        for name in LLM_PROVIDERS:
            prov = build_one_llm(name, self.settings)
            infos.append(ProviderInfo(
                name=name, model=getattr(prov, "_model", ""),
                configured=configured.get(name, False), capabilities=prov.capabilities(),
            ))
        return ProvidersInfo(active=list(active), embedder=self.embedder.name, providers=infos)

    def get_chunk(self, repo_id: str, chunk_id: str) -> ChunkView:
        """Fetch a single chunk for citation drill-down (docs/05 §5.7)."""
        if self.registry.get(repo_id) is None:
            raise RepoNotFoundError(repo_id)
        hit = self.chroma.get_chunk(repo_id, chunk_id)
        if hit is None:
            raise ChunkNotFoundError(chunk_id)
        meta = hit.get("metadata", {}) or {}
        return ChunkView(
            chunk_id=hit["id"],
            repo_id=repo_id,
            file=meta.get("path", ""),
            symbol_path=meta.get("symbol_path", ""),
            type=meta.get("type", ""),
            language=meta.get("language", ""),
            start_line=int(meta.get("start_line", 0) or 0),
            end_line=int(meta.get("end_line", 0) or 0),
            code=hit.get("document", "") or "",
        )

    # ── chat ──
    def _require_ready(self, repo_id: str) -> RepoRecord:
        record = self.registry.get(repo_id)
        if record is None:
            raise RepoNotFoundError(repo_id)
        if record.state.value != "ready":
            raise RepoNotReadyError(repo_id)
        return record

    def _orchestrator_for(self, req: ChatRequest) -> ChatOrchestrator:
        """Use the default orchestrator, or a one-off with a per-request provider override."""
        if req.provider and req.provider.lower() != self.llm.name.lower():
            from archintel.core.providers.factory import build_one_llm
            llm = build_one_llm(req.provider, self.settings)
            return ChatOrchestrator(
                self._retriever, llm, self.gaps_store,
                graph=self.graph, chroma=self.chroma, embedder=self.embedder, meter=self.meter,
            )
        return self._chat

    def chat(self, req: ChatRequest) -> ChatResponse:
        """Answer a question (non-streaming)."""
        record = self._require_ready(req.repo_id)
        return self._orchestrator_for(req).answer(
            req, repo_name=f"{record.owner}/{record.name}", commit_sha=record.commit_sha or ""
        )

    async def chat_stream(self, req: ChatRequest) -> AsyncIterator[tuple[str, object]]:
        """Answer a question (streaming SSE events)."""
        record = self._require_ready(req.repo_id)
        async for event in self._orchestrator_for(req).stream(
            req, repo_name=f"{record.owner}/{record.name}", commit_sha=record.commit_sha or ""
        ):
            yield event

    # ── diff-aware chat (docs/16, Phase 9) ──
    def diff_chat(self, req: DiffChatRequest) -> DiffChatResponse:
        """Answer a question about a change: overlay diff → blast radius + gap delta → answer."""
        from archintel.core.diff import answer as diff_answer
        from archintel.core.diff import blast as diff_blast
        from archintel.core.diff import gapdelta as diff_gapdelta
        from archintel.core.diff import overlay as diff_overlay
        from archintel.core.diff import parser as diff_parser
        from archintel.core.models.diff import DiffChatResponse

        record = self._require_ready(req.repo_id)
        diff_text, head_files = self._resolve_diff(req, record)
        file_diffs = diff_parser.parse_unified_diff(diff_text)
        base_nodes = self.graph.all_nodes(req.repo_id)
        overlay = diff_overlay.build_overlay(req.repo_id, file_diffs, base_nodes, head_files)
        blast = diff_blast.blast_radius(self.graph, req.repo_id, overlay.affected_base_ids)
        base_gaps = self.gaps_store.query(req.repo_id, limit=1000).gaps
        gap_delta = diff_gapdelta.compute_gap_delta(req.repo_id, overlay, base_gaps, self.graph)
        text, citations, provider, model, cost = diff_answer.answer_diff(
            self.llm, self._retriever, self.meter, req.repo_id, req, overlay, blast, gap_delta,
        )
        return DiffChatResponse(
            repo_id=req.repo_id, answer=text, citations=citations, diff_stats=overlay.stats,
            blast_radius=blast, gap_delta=gap_delta, provider_used=provider, model_used=model,
            estimated_cost_usd=cost,
        )

    def _resolve_diff(self, req: DiffChatRequest, record: RepoRecord) -> tuple[str, dict[str, str]]:
        """Return (unified-diff text, {changed_path: head_content}). head_files empty unless
        we can read the working tree (git base/head mode)."""
        from archintel.core.diff import parser as diff_parser
        from archintel.core.diff import source as diff_source

        if req.diff:
            return req.diff, {}
        if req.pr_url:
            parsed = diff_source.parse_pr_url(req.pr_url)
            if parsed is None:
                raise ValueError(f"not a PR URL: {req.pr_url}")
            owner, name, number = parsed
            return diff_source.fetch_pr_diff(owner, name, number, self.settings.github_token), {}
        if req.base and req.head:
            workdir = self._cloner.workdir(record.repo_url)
            if workdir is None:
                raise ValueError("repo working directory unavailable for git diff")
            text = diff_source.git_diff(workdir, req.base, req.head)
            head_files = {
                fd.path: diff_source.show_file(workdir, req.head, fd.path)
                for fd in diff_parser.parse_unified_diff(text)
                if not fd.is_deleted
            }
            return text, head_files
        raise ValueError("provide one of: diff, pr_url, or (base + head)")

    # ── health ──
    def health(self) -> dict[str, str]:
        """Reachability of stores + providers, for /healthz."""
        return {
            "chroma": "reachable" if self.chroma.ping() else "unreachable",
            "registry": "reachable" if self.registry.ping() else "unreachable",
            "llm_provider": self.llm.name,
            "embedder": self.embedder.name,
        }
