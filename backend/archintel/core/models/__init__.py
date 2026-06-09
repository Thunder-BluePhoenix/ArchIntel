"""Canonical Pydantic data layer (docs/04). Phase 0 subset.

Graph/gap fields exist on the models with empty defaults so later phases can populate
them without a schema change.
"""

from archintel.core.models.chat import (
    ChatMessage,
    ChatRequest,
    ChatResponse,
    Citation,
)
from archintel.core.models.chunk import Chunk, ChunkType, Language
from archintel.core.models.chunkview import ChunkView
from archintel.core.models.cost import CostBucket, CostSummary, RepoCostReport
from archintel.core.models.diff import (
    BlastRadius,
    DiffChatRequest,
    DiffChatResponse,
    DiffStats,
    GapDelta,
)
from archintel.core.models.gap import (
    Gap,
    GapEvidence,
    GapFamily,
    GapsResponse,
    GapType,
    Severity,
)
from archintel.core.models.graph import (
    GraphEdge,
    GraphNode,
    GraphQueryInterpretation,
    GraphQueryRequest,
    GraphQueryResult,
    GraphSlice,
)
from archintel.core.models.group import (
    CreateGroupRequest,
    CrossRepoEdge,
    GroupGaps,
    GroupGraph,
    GroupMemberRequest,
    RepoGroup,
)
from archintel.core.models.health import (
    HealthDragger,
    HealthReport,
    HealthScore,
    HealthTrendPoint,
    SubScores,
)
from archintel.core.models.provider import (
    Completion,
    CompletionChunk,
    EmbeddingResult,
    ProviderCapabilities,
    ProviderInfo,
    ProvidersInfo,
)
from archintel.core.models.quality import ChunkQualityMetrics, ChunkSizeDistribution
from archintel.core.models.repo import (
    IndexRequest,
    IndexResponse,
    RepoRecord,
    RepoState,
    RepoStatus,
)
from archintel.core.models.synapse import (
    ConsistencyReport,
    Episode,
    StructuredRecall,
)

__all__ = [
    "ChatMessage",
    "ChatRequest",
    "ChatResponse",
    "Citation",
    "Chunk",
    "ChunkType",
    "ChunkView",
    "BlastRadius",
    "CostBucket",
    "CostSummary",
    "DiffChatRequest",
    "DiffChatResponse",
    "DiffStats",
    "GapDelta",
    "Gap",
    "RepoCostReport",
    "GapEvidence",
    "GapFamily",
    "GapType",
    "GapsResponse",
    "GraphEdge",
    "GraphNode",
    "GraphSlice",
    "GraphQueryInterpretation",
    "GraphQueryRequest",
    "GraphQueryResult",
    "CreateGroupRequest",
    "CrossRepoEdge",
    "GroupGaps",
    "GroupGraph",
    "GroupMemberRequest",
    "RepoGroup",
    "ConsistencyReport",
    "Episode",
    "StructuredRecall",
    "ChunkQualityMetrics",
    "ChunkSizeDistribution",
    "HealthDragger",
    "HealthReport",
    "HealthScore",
    "HealthTrendPoint",
    "Language",
    "Severity",
    "SubScores",
    "Completion",
    "CompletionChunk",
    "ProviderInfo",
    "ProvidersInfo",
    "EmbeddingResult",
    "ProviderCapabilities",
    "IndexRequest",
    "IndexResponse",
    "RepoRecord",
    "RepoState",
    "RepoStatus",
]
