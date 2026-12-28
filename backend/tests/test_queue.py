"""Unit tests for RedisJobQueue enqueue/dequeue serialization."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock
from uuid import uuid4

from app.queue.redis import RedisJobQueue
from app.repositories.memory import MemoryRepositoryBundle


def test_redis_queue_enqueue_and_dequeue() -> None:
    async def _run() -> None:
        fake_redis = AsyncMock()
        stored: list[str] = []

        async def _rpush(key: str, val: str) -> int:
            stored.append(val)
            return len(stored)

        async def _blpop(key: str, timeout: int = 5):
            if not stored:
                return None
            return (key, stored.pop(0))

        fake_redis.rpush.side_effect = _rpush
        fake_redis.blpop.side_effect = _blpop

        queue = RedisJobQueue("redis://unused", queue_key="test:jobs", client=fake_redis)
        repos = MemoryRepositoryBundle()
        conn_id = uuid4()

        result = await queue.enqueue(repos, conn_id, force=True)
        assert result is None
        assert len(stored) == 1

        job = await queue.dequeue(timeout_seconds=1)
        assert job is not None
        assert job.connection_id == conn_id
        assert job.force is True

        assert await queue.dequeue(timeout_seconds=1) is None

    asyncio.run(_run())
