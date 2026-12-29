"""Experiment 1: In-worker concurrency ONLY (asyncio.Semaphore + concurrent tasks).

Uses the exact same RunService, DB queries, and per-job httpx.Client as baseline.
Run from repo root:
    PYTHONPATH=backend QUEUE_BACKEND=redis .venv/bin/python benchmark/experiments/worker_concurrent.py --concurrency 16
"""

from __future__ import annotations

import argparse
import asyncio
import logging

from app.api.deps import get_queue, get_repos
from app.config import settings
from app.queue.base import JobPayload
from app.services.pipeline import run_service

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("worker_concurrent")


async def _handle_job(job: JobPayload, sem: asyncio.Semaphore) -> None:
    try:
        async for repos in get_repos():
            run = await run_service.execute_connection(repos, job.connection_id, force=job.force)
            logger.info(
                "Finished %s status=%s (%dms)", job.connection_id, run.status, run.duration_ms
            )
            break
    except Exception:
        logger.exception("Job failed for %s", job.connection_id)
    finally:
        sem.release()


async def main(concurrency: int) -> None:
    if settings.storage_backend == "postgres":
        from app.repositories.postgres.db import init_db

        await init_db()

    queue = get_queue()
    sem = asyncio.Semaphore(concurrency)
    tasks: set[asyncio.Task] = set()
    logger.info("Concurrent worker started (concurrency=%d)", concurrency)

    try:
        while True:
            await sem.acquire()
            job = await queue.dequeue(timeout_seconds=5)
            if job is None:
                sem.release()
                continue
            task = asyncio.create_task(_handle_job(job, sem))
            tasks.add(task)
            task.add_done_callback(tasks.discard)
    except (KeyboardInterrupt, asyncio.CancelledError):
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
    finally:
        await queue.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--concurrency", type=int, default=16)
    args = parser.parse_args()
    asyncio.run(main(args.concurrency))
