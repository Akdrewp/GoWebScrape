"""FastAPI dependency injection — hides the concrete database behind RepositoryBundle."""

from __future__ import annotations

from collections.abc import AsyncIterator

from app.config import settings
from app.queue.base import JobQueue
from app.queue.inline import InlineJobQueue
from app.repositories.base import RepositoryBundle
from app.repositories.memory import MemoryRepositoryBundle

_memory_bundle = MemoryRepositoryBundle()
_inline_queue = InlineJobQueue()
_redis_queue: JobQueue | None = None


def get_queue() -> JobQueue:
    """Return the configured JobQueue (inline monolith or Redis split mode)."""
    global _redis_queue
    if settings.queue_backend == "redis":
        if _redis_queue is None:
            from app.queue.redis import RedisJobQueue

            _redis_queue = RedisJobQueue(settings.redis_url, settings.redis_queue_key)
        return _redis_queue
    return _inline_queue


async def get_repos() -> AsyncIterator[RepositoryBundle]:
    """Yield the configured RepositoryBundle (PostgreSQL or In-Memory)."""
    if settings.storage_backend == "memory":
        yield _memory_bundle
        return

    from app.repositories.postgres.db import SessionLocal
    from app.repositories.postgres.repos import PostgresRepositoryBundle

    async with SessionLocal() as session:
        yield PostgresRepositoryBundle(session)
