"""Ingestion pipeline orchestrator (docs/06 §6.1).

Phase 0 path: resolve+register → clone → discover → chunk → embed → store → READY.
Graphing and gap detection (Phase 3) are skipped. Each stage updates the registry so
/repo-status reflects live progress. The pipeline is framework-free (layering rule).
"""

from __future__ import annotations

import time
from collections import Counter

import structlog

from archintel.core.api_routes import extract_routes
from archintel.core.chunking.registry import default_chunkers, pick_chunker
from archintel.core.cost.meter import CostMeter
from archintel.core.gaps.runner import run_detectors
from archintel.core.graph.builder import build_call_graph
from archintel.core.graph.store import GraphStore
from archintel.core.health.score import compute_health
from archintel.core.ids import make_repo_id
from archintel.core.ingestion.cloner import Cloner
from archintel.core.ingestion.commits import CommitInfo
from archintel.core.ingestion.discovery import Discovery
from archintel.core.ingestion.history import CommitHistoryStore, ingest_history
from archintel.core.metrics.quality import compute_quality_metrics
from archintel.core.models.chunk import Chunk
from archintel.core.models.repo import STATE_PROGRESS, RepoRecord, RepoState
from archintel.core.notify import notify_health_delta
from archintel.core.providers.base import EmbeddingProvider
from archintel.core.retrieval.embedding_text import build_embedding_text
from archintel.core.retrieval.holefinder import calibrate_threshold
from archintel.core.store.chroma import ChromaStore
from archintel.core.store.gapstore import GapStore
from archintel.core.store.healthstore import HealthStore
from archintel.core.store.qualitystore import QualityStore
from archintel.core.store.registry import RepoRegistry

log = structlog.get_logger(__name__)


class IngestionPipeline:
    """Runs a single repo through the Phase 0 ingestion stages."""

    def __init__(
        self,
        *,
        registry: RepoRegistry,
        chroma: ChromaStore,
        embedder: EmbeddingProvider,
        cloner: Cloner,
        discovery: Discovery,
        graph: GraphStore,
        gaps: GapStore,
        health: HealthStore,
        meter: CostMeter,
        quality: QualityStore,
        chunk_window_lines: int = 50,
        embed_batch: int = 256,
        notify_webhook_url: str = "",
        health_notify_delta: float = 5.0,
    ) -> None:
        self._registry = registry
        self._chroma = chroma
        self._embedder = embedder
        self._cloner = cloner
        self._discovery = discovery
        self._graph = graph
        self._gaps = gaps
        self._health = health
        self._meter = meter
        self._quality = quality
        self._chunkers = default_chunkers(window_lines=chunk_window_lines)
        self._embed_batch = embed_batch
        self._notify_url = notify_webhook_url
        self._notify_delta = health_notify_delta
        self._history = CommitHistoryStore(registry._path)

    def repo_id_for(self, repo_url: str, ref: str | None) -> str:
        """Compute the stable repo_id for a request (used to reply before work starts)."""
        from archintel.core.ids import parse_repo_url

        owner, name = parse_repo_url(repo_url)
        return make_repo_id(owner, name, self._embedder.name)

    def run(self, repo_url: str, ref: str | None) -> RepoRecord:
        """Execute the full pipeline synchronously; returns the final RepoRecord.

        On failure the repo is marked FAILED with an error and the exception is re-raised
        to the caller (the job runner logs it). Partial state is never marked READY.
        """
        repo_id = self.repo_id_for(repo_url, ref)
        log.info("ingest.start", repo_id=repo_id, repo_url=repo_url, ref=ref)

        record = RepoRecord(
            repo_id=repo_id,
            repo_url=repo_url,
            owner="",
            name="",
            ref=ref or "",
            state=RepoState.QUEUED,
            embedding_model=self._embedder.name,
        )
        self._registry.upsert(record)

        try:
            # ── clone ──
            self._registry.set_progress(
                repo_id, RepoState.CLONING, STATE_PROGRESS[RepoState.CLONING], "cloning"
            )
            cloned = self._cloner.clone(repo_url, ref)
            record.owner, record.name = cloned.owner, cloned.name
            record.ref, record.commit_sha = cloned.ref, cloned.commit_sha
            self._registry.upsert(record)
            log.info("ingest.cloned", repo_id=repo_id, sha=cloned.commit_sha)

            # ── discover ──
            self._registry.set_progress(
                repo_id, RepoState.PARSING, STATE_PROGRESS[RepoState.PARSING], "discovering files"
            )
            discovered = self._discovery.discover(cloned.path)
            log.info(
                "ingest.discovered",
                repo_id=repo_id,
                files=len(discovered.files),
                excluded_dir=discovered.excluded_by_dir,
                excluded_size=discovered.excluded_by_size,
            )
            if not discovered.files:
                raise ValueError("no_files_discovered")

            # ── chunk (AST chunkers + commit metadata) ──
            self._registry.set_progress(
                repo_id, RepoState.CHUNKING, STATE_PROGRESS[RepoState.CHUNKING], "chunking"
            )
            commits = CommitInfo(cloned.path)
            chunks: list[Chunk] = []
            for f in discovered.files:
                chunker = pick_chunker(self._chunkers, f.path)
                if chunker is None:
                    continue
                try:
                    text = f.abs_path.read_text(encoding="utf-8", errors="replace")
                except OSError as exc:  # skip-and-continue (docs/26 §2d)
                    log.warning("ingest.read_failed", repo_id=repo_id, file=f.path, error=str(exc))
                    continue
                sha, ts, author = commits.for_file_full(f.path)
                churn = commits.churn_count(f.path)
                for chunk in chunker.chunk(repo_id, f.path, text, self._embedder.name):
                    chunk.last_modified_commit = sha
                    chunk.last_modified_ts = ts
                    chunk.last_author = author
                    chunk.churn_count = churn
                    chunks.append(chunk)
            log.info("ingest.chunked", repo_id=repo_id, chunks=len(chunks))
            if not chunks:
                raise ValueError("no_chunks_produced")

            # annotate API endpoints served/called (for cross-repo frontend↔backend edges)
            for chunk in chunks:
                chunk.provided_routes, chunk.consumed_routes = extract_routes(chunk.code)

            # ── graphing: resolve calls → edges; fill calls_out/called_by/has_test/centrality ──
            self._registry.set_progress(
                repo_id, RepoState.GRAPHING,
                STATE_PROGRESS[RepoState.GRAPHING], "building call graph",
            )
            graph_data = build_call_graph(chunks)
            self._graph.replace_repo(
                repo_id, graph_data.nodes, graph_data.edges, graph_data.metrics
            )
            tested = sum(1 for c in chunks if c.has_test)
            log.info(
                "ingest.graphed",
                repo_id=repo_id, edges=len(graph_data.edges), nodes=len(chunks), tested=tested,
            )

            # ── chunking-quality metrics (docs/21): intrinsic pipeline health ──
            quality = compute_quality_metrics(chunks, commit_sha=cloned.commit_sha)
            self._quality.put(repo_id, quality)
            if quality.warnings:
                log.warning("ingest.quality_warnings", repo_id=repo_id,
                            resolution=quality.call_resolution_rate, count=len(quality.warnings))

            # ── re-index diff: embed only added/changed; delete removed (docs/12 §12.3) ──
            self._registry.set_progress(
                repo_id, RepoState.EMBEDDING, STATE_PROGRESS[RepoState.EMBEDDING], "embedding"
            )
            existing = self._chroma.existing_ids(repo_id)
            new_ids = {c.chunk_id for c in chunks}
            # chunk_id embeds content_hash, so a changed body → new id (old id falls into removed).
            to_upsert = [c for c in chunks if c.chunk_id not in existing]
            removed = list(existing - new_ids)
            self._chroma.delete_chunks(repo_id, removed)

            # cost cap: reject before incurring embedding cost if the estimate exceeds the cap
            embed_texts = [build_embedding_text(c) for c in to_upsert]
            self._meter.check_index_budget(
                self._embedder.name, CostMeter.estimate_tokens(embed_texts)
            )

            # Respect the embedder's preferred max batch size (docs/06 §6.3).
            max_batch = getattr(self._embedder, "max_batch", self._embed_batch)
            batch_size = min(self._embed_batch, max_batch)
            for start in range(0, len(to_upsert), batch_size):
                batch = to_upsert[start : start + batch_size]
                texts = embed_texts[start : start + batch_size]
                vectors = self._embedder.embed(texts)
                self._chroma.upsert_chunks(repo_id, batch, vectors)
                self._meter.record_embed(
                    "embedding", self._embedder.name, repo_id=repo_id,
                    embed_tokens=CostMeter.estimate_tokens(texts),
                )
                done = min(start + self._embed_batch, len(to_upsert))
                self._registry.set_progress(
                    repo_id,
                    RepoState.EMBEDDING,
                    STATE_PROGRESS[RepoState.EMBEDDING],
                    f"embedding {done}/{len(to_upsert)} changed "
                    f"({len(chunks) - len(to_upsert)} unchanged, {len(removed)} removed)",
                )
            log.info(
                "ingest.embedded",
                repo_id=repo_id, total=len(chunks), changed=len(to_upsert),
                unchanged=len(chunks) - len(to_upsert), removed=len(removed),
            )

            # ── similarity calibration for embedding-hole detection (docs/09 §9.3.2) ──
            _calibrate_similarity(repo_id, to_upsert or chunks, self._embedder, self._registry)

            # ── centroid for coarse-to-fine multi-repo fan-out (docs/13) ──
            self._chroma.compute_and_store_centroid(repo_id)

            # ── commit history ingestion (historical layer) ──
            commit_records = ingest_history(cloned.path)
            if commit_records:
                self._history.replace_repo(repo_id, commit_records)
                log.info("ingest.history", repo_id=repo_id, commits=len(commit_records))

            # Compute revert-risk file set from commit messages for staleness detectors
            reverted_files: frozenset[str] = frozenset()
            if commit_records:
                _revert_files: set[str] = set()
                for rec in commit_records:
                    if "revert" in rec.message.lower():
                        _revert_files.update(rec.files)
                reverted_files = frozenset(_revert_files)

            # ── detecting gaps: negative retrieval over the indexed structure (docs/06 §6.5) ──
            self._registry.set_progress(
                repo_id, RepoState.DETECTING_GAPS,
                STATE_PROGRESS[RepoState.DETECTING_GAPS], "detecting gaps",
            )
            # Preserve first_seen_at so gap age accumulates across re-indexes
            prior_first_seen = self._gaps.get_prior_first_seen(repo_id)
            gaps = run_detectors(
                repo_id, chunks,
                prior_first_seen=prior_first_seen,
                reverted_files=reverted_files,
            )
            self._gaps.replace_repo(
                repo_id, gaps, computed_at=int(time.time()), commit_sha=cloned.commit_sha
            )
            # health score (docs/17): a presentation roll-up of gaps + graph, recorded per index
            prev_health = self._health.latest(repo_id)
            health = compute_health(repo_id, chunks, gaps, commit_sha=cloned.commit_sha)
            self._health.record(health)
            log.info("ingest.gaps", repo_id=repo_id, gaps=len(gaps), health=health.overall)

            # ── health-delta notification (docs/18 §18.4) ──
            if health.overall is not None:
                notify_health_delta(
                    repo_name=f"{record.owner}/{record.name}",
                    commit_sha=cloned.commit_sha or "",
                    before=prev_health.overall if prev_health else None,
                    after=health.overall,
                    webhook_url=self._notify_url,
                    min_delta=self._notify_delta,
                )

            # ── finalize ──
            languages = Counter(c.language.value for c in chunks)
            self._registry.mark_ready(repo_id, len(chunks), dict(languages))
            record = self._registry.get(repo_id) or record
            log.info("ingest.ready", repo_id=repo_id, chunks=len(chunks))
            return record

        except Exception as exc:  # noqa: BLE001 - record + re-raise
            self._registry.mark_failed(repo_id, str(exc))
            log.error("ingest.failed", repo_id=repo_id, error=str(exc))
            raise


def _calibrate_similarity(
    repo_id: str,
    chunks: list,
    embedder: EmbeddingProvider,
    registry: RepoRegistry,
    *,
    sample_size: int = 200,
) -> None:
    """Sample chunk→self similarities to calibrate hole-detection thresholds (docs/09 §9.3.2).

    Uses the first N chunks' embedding texts as proxy queries — a chunk should be its own
    nearest neighbour, giving us the upper end of the similarity distribution to calibrate
    HOLE_SOFT_THRESHOLD against.
    """
    from archintel.core.retrieval.embedding_text import build_embedding_text

    sample = chunks[:sample_size] if len(chunks) > sample_size else chunks
    if not sample:
        return
    try:
        texts = [build_embedding_text(c) for c in sample]
        vecs = embedder.embed(texts)
        # cosine self-similarity = dot(v, v) / (|v||v|) = 1.0 for unit vecs;
        # for non-unit vecs compute it properly.
        import math
        sims: list[float] = []
        for v in vecs:
            norm = math.sqrt(sum(x * x for x in v))
            sims.append(1.0 if norm < 1e-9 else round(sum(x * x for x in v) / (norm * norm), 4))
        cal = calibrate_threshold(sims)
        registry.set_sim_calibration(repo_id, cal["p50"], cal["p90"])
    except Exception:  # noqa: BLE001 - calibration is best-effort
        pass
