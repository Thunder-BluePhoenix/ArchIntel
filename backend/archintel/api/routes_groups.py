"""Repo-group endpoints (docs/13): create/manage groups + cross-repo graph & gaps."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from archintel.core.engine import ArchIntelEngine
from archintel.core.models.group import (
    CreateGroupRequest,
    GroupGaps,
    GroupGraph,
    GroupMemberRequest,
    RepoGroup,
)
from archintel.deps import get_engine

router = APIRouter()


@router.post("/repo-groups", response_model=RepoGroup)
def create_group(
    req: CreateGroupRequest, engine: ArchIntelEngine = Depends(get_engine)
) -> RepoGroup:
    """Create a group (members must share one embedding model)."""
    return engine.create_group(req.name, req.member_repo_ids)


@router.get("/repo-groups", response_model=list[RepoGroup])
def list_groups(engine: ArchIntelEngine = Depends(get_engine)) -> list[RepoGroup]:
    return engine.list_groups()


@router.get("/repo-groups/{group_id}", response_model=RepoGroup)
def get_group(group_id: str, engine: ArchIntelEngine = Depends(get_engine)) -> RepoGroup:
    return engine.get_group(group_id)


@router.post("/repo-groups/{group_id}/members", response_model=RepoGroup)
def add_member(
    group_id: str, req: GroupMemberRequest, engine: ArchIntelEngine = Depends(get_engine)
) -> RepoGroup:
    return engine.add_group_member(group_id, req.repo_id)


@router.delete("/repo-groups/{group_id}/members/{repo_id}", response_model=RepoGroup)
def remove_member(
    group_id: str, repo_id: str, engine: ArchIntelEngine = Depends(get_engine)
) -> RepoGroup:
    return engine.remove_group_member(group_id, repo_id)


@router.get("/repo-groups/{group_id}/graph", response_model=GroupGraph)
def group_graph(group_id: str, engine: ArchIntelEngine = Depends(get_engine)) -> GroupGraph:
    """Repos as container nodes + inferred cross-repo edges."""
    return engine.group_graph(group_id)


@router.get("/repo-groups/{group_id}/gaps", response_model=GroupGaps)
def group_gaps(group_id: str, engine: ArchIntelEngine = Depends(get_engine)) -> GroupGaps:
    """Per-repo gap rollup + cross-service findings."""
    return engine.group_gaps(group_id)
