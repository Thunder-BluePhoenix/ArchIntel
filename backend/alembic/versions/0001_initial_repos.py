"""initial repos table (Phase 0 baseline)

Creates the `repos` registry table. This matches the idempotent `CREATE TABLE IF NOT
EXISTS` schema in core/store/registry.py — Alembic is the authoritative schema going
forward; the runtime DDL remains as a dev self-heal and is kept identical (docs/10
decision log).

Revision ID: 0001
Revises:
Create Date: 2026-06-04
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "repos",
        sa.Column("repo_id", sa.Text(), primary_key=True),
        sa.Column("repo_url", sa.Text(), nullable=False),
        sa.Column("owner", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("ref", sa.Text(), nullable=False),
        sa.Column("commit_sha", sa.Text()),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("embedding_model", sa.Text(), nullable=False),
        sa.Column("chunk_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("languages", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("progress", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("step_detail", sa.Text()),
        sa.Column("indexed_at", sa.Integer()),
        sa.Column("error", sa.Text()),
    )


def downgrade() -> None:
    op.drop_table("repos")
