"""Black-box PostgreSQL repository contract tests."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from app.repositories.postgres.db import SessionLocal, engine, init_db
from app.repositories.postgres.repos import PostgresRepositoryBundle

try:
    from tests.test_repositories import run_repository_contract
except ImportError:
    from test_repositories import run_repository_contract

_TABLES = (
    "extraction_runs",
    "extractors",
    "connections",
    "resources",
    "schemas",
    "llm_providers",
)


async def _truncate_all() -> None:
    async with SessionLocal() as session:
        await session.execute(
            text(f"TRUNCATE TABLE {', '.join(_TABLES)} RESTART IDENTITY CASCADE")
        )
        await session.commit()


@pytest.mark.postgres
async def test_postgres_repository_contract() -> None:
    """Run the DB-agnostic repository contract against a live PostgreSQL database."""
    try:
        await init_db()
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"PostgreSQL is not reachable: {exc}")

    try:
        await _truncate_all()
        async with SessionLocal() as session:
            repos = PostgresRepositoryBundle(session)
            await run_repository_contract(repos)
    finally:
        try:
            await _truncate_all()
        finally:
            await engine.dispose()
