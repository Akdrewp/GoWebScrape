"""Redis-backed JobQueue using a Redis list (RPUSH / BLPOP)."""

from __future__ import annotations

from uuid import UUID

from redis.asyncio import Redis
from redis.exceptions import TimeoutError as RedisTimeoutError

from app.domain.models import ExtractionRun
from app.queue.base import JobPayload
from app.repositories.base import RepositoryBundle


class RedisJobQueue:
    def __init__(self, redis_url: str, queue_key: str = "webscraper:jobs", client: Redis | None = None) -> None:
        self._client = client or Redis.from_url(
            redis_url, decode_responses=True, socket_timeout=10.0
        )
        self._queue_key = queue_key

    async def enqueue(
        self,
        repos: RepositoryBundle,
        connection_id: UUID,
        force: bool = False,
    ) -> ExtractionRun | None:
        payload = JobPayload(connection_id=connection_id, force=force)
        await self._client.rpush(self._queue_key, payload.model_dump_json())
        return None

    async def dequeue(self, timeout_seconds: int = 5) -> JobPayload | None:
        try:
            item = await self._client.blpop(self._queue_key, timeout=timeout_seconds)
        except RedisTimeoutError:
            return None
        if not item:
            return None
        _, raw_json = item
        return JobPayload.model_validate_json(raw_json)

    async def close(self) -> None:
        await self._client.aclose()
