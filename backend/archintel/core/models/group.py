"""Multi-repo group models (docs/13)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class RepoGroup(BaseModel):
    group_id: str
    name: str
    embedding_model: str            # uniform across members (docs/13 §13.2)
    member_repo_ids: list[str] = Field(default_factory=list)
    created_at: int = 0


class CrossRepoEdge(BaseModel):
    """An inferred edge between two repos in a group (docs/13 §13.4)."""

    source_repo_id: str
    target_repo_id: str
    kind: str                       # http_call | import_dep | shared_symbol | event_topic | grpc
    confidence: float
    evidence: str = ""


class CreateGroupRequest(BaseModel):
    name: str
    member_repo_ids: list[str] = Field(default_factory=list)


class GroupMemberRequest(BaseModel):
    repo_id: str


class GroupGraph(BaseModel):
    """Repos as container nodes + flagged cross-repo edges (docs/13 §13.4)."""

    group_id: str
    repos: list[dict] = Field(default_factory=list)        # {repo_id, name, node_count}
    cross_repo_edges: list[CrossRepoEdge] = Field(default_factory=list)


class GroupGaps(BaseModel):
    """Per-repo gap rollup + cross-service consistency findings (docs/13 §13.5)."""

    group_id: str
    per_repo: list[dict] = Field(default_factory=list)     # {repo_id, name, total, by_severity}
    cross_service: list[str] = Field(default_factory=list)
