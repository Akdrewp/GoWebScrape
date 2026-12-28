"""Standalone Worker entrypoint (pulls jobs from Redis and runs the extraction pipeline)."""

from __future__ import annotations

import asyncio
import logging

from app.api.deps import get_queue, get_repos
from app.config import settings
from app.services.pipeline import run_service

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("worker_main")


async def main() -> None:
    if settings.storage_backend == "postgres":
        from app.repositories.postgres.db import init_db

        await init_db()

    queue = get_queue()
    logger.info(
        "Worker started (queue_backend=%s, redis_url=%s)",
        settings.queue_backend,
        settings.redis_url,
    )

    try:
        while True:
            job = await queue.dequeue(timeout_seconds=5)
            if job is None:
                continue
            logger.info("Picked up job connection_id=%s force=%s", job.connection_id, job.force)
            async for repos in get_repos():
                try:
                    run = await run_service.execute_connection(
                        repos, job.connection_id, force=job.force
                    )
                    logger.info(
                        "Finished connection_id=%s status=%s llm_called=%s (%dms)",
                        job.connection_id,
                        run.status,
                        run.llm_called,
                        run.duration_ms,
                    )
                except Exception:
                    logger.exception("Job failed for connection_id=%s", job.connection_id)
                break
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        await queue.close()


if __name__ == "__main__":
    asyncio.run(main())
