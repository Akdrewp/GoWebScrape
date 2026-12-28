"""FastAPI dependency injection — hides the concrete database behind RepositoryBundle."""

from __future__ import annotations

from collections.abc import AsyncIterator

from app.config import settings
from app.repositories.base import RepositoryBundle
from app.repositories.memory import MemoryRepositoryBundle

_memory_bundle = MemoryRepositoryBundle()


async def get_repos() -> AsyncIterator[RepositoryBundle]:
    """Yield the configured RepositoryBundle (PostgreSQL or In-Memory)."""
    if settings.storage_backend == "memory":
        yield _memory_bundle
        return

    from app.repositories.postgres.db import SessionLocal
    from app.repositories.postgres.repos import PostgresRepositoryBundle

    async with SessionLocal() as session:
        yield PostgresRepositoryBundle(session)
