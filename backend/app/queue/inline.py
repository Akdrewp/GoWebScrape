"""Inline (monolith) JobQueue — executes RunService immediately in-process."""

from __future__ import annotations

from uuid import UUID

from app.domain.models import ExtractionRun
from app.queue.base import JobPayload
from app.repositories.base import RepositoryBundle
from app.services.pipeline import run_service


class InlineJobQueue:
    async def enqueue(
        self,
        repos: RepositoryBundle,
        connection_id: UUID,
        force: bool = False,
    ) -> ExtractionRun | None:
        return await run_service.execute_connection(repos, connection_id, force=force)

    async def dequeue(self, timeout_seconds: int = 5) -> JobPayload | None:
        return None

    async def close(self) -> None:
        return None
