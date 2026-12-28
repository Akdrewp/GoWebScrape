"""Standalone Scheduler entrypoint (enqueues scheduled connections into Redis)."""

from __future__ import annotations

import asyncio
import logging

from app.api.deps import get_queue, get_repos
from app.config import settings
from app.services.scheduler import SchedulerService

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("scheduler_main")


async def main() -> None:
    if settings.storage_backend == "postgres":
        from app.repositories.postgres.db import init_db

        await init_db()

    queue = get_queue()
    scheduler = SchedulerService(get_repos, queue=queue)
    await scheduler.start()
    logger.info("Standalone scheduler running (queue_backend=%s)", settings.queue_backend)

    try:
        while True:
            await asyncio.sleep(3600)
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        scheduler.shutdown()
        await queue.close()


if __name__ == "__main__":
    asyncio.run(main())
