"""Alembic migration environment for the ArchIntel SQLite registry.

The database URL is resolved from the application Settings (SQLITE_PATH), so migrations
target the same DB the app uses. Runs in offline or online mode.
"""

from __future__ import annotations

from logging.config import fileConfig
from pathlib import Path

from sqlalchemy import engine_from_config, pool

from alembic import context
from archintel.config import get_settings

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Resolve the SQLite URL from Settings (overridable via SQLITE_PATH env).
_db_path = get_settings().sqlite_path

# Ensure the parent directory exists — SQLite cannot create missing ancestors.
Path(_db_path).parent.mkdir(parents=True, exist_ok=True)

config.set_main_option("sqlalchemy.url", f"sqlite:///{_db_path}")

# Phase 0 uses raw SQL DDL (no SQLAlchemy models), so there is no autogenerate target.
target_metadata = None


def run_migrations_offline() -> None:
    """Run migrations without a live DB connection (emits SQL)."""
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=True,  # required for SQLite ALTERs
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations against a live DB connection."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
