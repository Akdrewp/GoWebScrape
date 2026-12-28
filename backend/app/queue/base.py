"""Swappable JobQueue Protocol for monolith (inline) vs split (Redis) execution."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from pydantic import BaseModel

from app.domain.models import ExtractionRun
from app.repositories.base import RepositoryBundle


class JobPayload(BaseModel):
    connection_id: UUID
    force: bool = False


class JobQueue(Protocol):
    async def enqueue(
        self,
        repos: RepositoryBundle,
        connection_id: UUID,
        force: bool = False,
    ) -> ExtractionRun | None: ...

    async def dequeue(self, timeout_seconds: int = 5) -> JobPayload | None: ...

    async def close(self) -> None: ...
