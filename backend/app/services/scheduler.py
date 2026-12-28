"""Background polling scheduler backed by APScheduler."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Callable
from uuid import UUID

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.domain.models import Connection
from app.queue.base import JobQueue
from app.repositories.base import RepositoryBundle
from app.services.pipeline import run_service

logger = logging.getLogger("scheduler")


class SchedulerService:
    def __init__(
        self,
        repos_factory: Callable[[], AsyncIterator[RepositoryBundle]],
        queue: JobQueue | None = None,
    ) -> None:
        self._repos_factory = repos_factory
        self._queue = queue
        self._scheduler = AsyncIOScheduler()

    async def start(self) -> None:
        self._scheduler.start()
        async for repos in self._repos_factory():
            connections = await repos.connections.list(enabled_only=True)
            for conn in connections:
                self.sync_connection(conn)
            break
        logger.info("Scheduler started")

    def shutdown(self) -> None:
        if self._scheduler.running:
            self._scheduler.shutdown(wait=False)
            logger.info("Scheduler stopped")

    def sync_connection(self, conn: Connection) -> None:
        job_id = str(conn.id)
        if not conn.enabled or not conn.schedule_interval_seconds:
            self.remove_connection(conn.id)
            return

        self._scheduler.add_job(
            self._run_job,
            trigger="interval",
            seconds=conn.schedule_interval_seconds,
            id=job_id,
            args=[conn.id],
            replace_existing=True,
        )
        logger.info("Scheduled connection %s every %ss", conn.id, conn.schedule_interval_seconds)

    def remove_connection(self, connection_id: UUID) -> None:
        job_id = str(connection_id)
        if self._scheduler.get_job(job_id):
            self._scheduler.remove_job(job_id)

    async def _run_job(self, connection_id: UUID) -> None:
        async for repos in self._repos_factory():
            try:
                if self._queue is not None:
                    await self._queue.enqueue(repos, connection_id)
                    logger.info("Enqueued scheduled job for %s", connection_id)
                else:
                    run = await run_service.execute_connection(repos, connection_id)
                    logger.info(
                        "Scheduled run for %s finished: status=%s llm_called=%s (%dms)",
                        connection_id,
                        run.status,
                        run.llm_called,
                        run.duration_ms,
                    )
            except Exception:
                logger.exception("Scheduled run failed for %s", connection_id)
            break
