"""Tuned worker: shared HTTP keep-alive pool + in-worker concurrency + Redis-backed LLM semaphore.

Allows high concurrency for fast HTTP/extractor jobs across N worker processes while
capping simultaneous LLM calls across ALL workers via a shared Redis slot counter.

Run from repo root:
    PYTHONPATH=backend QUEUE_BACKEND=redis .venv/bin/python benchmark/experiments/worker_tuned.py --concurrency 8 --llm-slots 2
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import time
from contextlib import asynccontextmanager
from uuid import UUID

import httpx
from redis.asyncio import Redis

from app.api.deps import get_queue, get_repos
from app.config import settings
from app.domain.models import (
    ConnectionUpdate,
    ExtractionMode,
    ExtractionRunCreate,
    RunStatus,
    utcnow,
)
from app.queue.base import JobPayload
from app.repositories.base import RepositoryBundle
from app.services.extractor import run_declarative_extractor
from app.services.pipeline import run_service
from app.services.validator import validate_against_schema

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("worker_tuned")

LLM_SLOT_KEY = "webscraper:llm_active_slots"


@asynccontextmanager
async def _acquire_llm_slot(rds: Redis, max_slots: int):
    """Distributed semaphore across all worker processes using Redis INCR/DECR."""
    while True:
        current = await rds.incr(LLM_SLOT_KEY)
        if current <= max_slots:
            await rds.expire(LLM_SLOT_KEY, 180)
            break
        await rds.decr(LLM_SLOT_KEY)
        await asyncio.sleep(0.05)
    try:
        yield
    finally:
        val = await rds.decr(LLM_SLOT_KEY)
        if val < 0:
            await rds.set(LLM_SLOT_KEY, 0)


async def _execute_tuned(
    repos: RepositoryBundle,
    http_client: httpx.AsyncClient,
    rds: Redis,
    max_llm_slots: int,
    connection_id: UUID,
    force: bool,
) -> None:
    conn = await repos.connections.get(connection_id)
    if not conn:
        return
    resource = await repos.resources.get(conn.resource_id)
    schema = await repos.schemas.get(conn.schema_id)
    active_extractor = await repos.extractors.get_active(conn.id)

    # Cold start or LLM mode -> acquire distributed LLM semaphore before calling Ollama
    if not resource or not schema or conn.mode != ExtractionMode.EXTRACTOR or not active_extractor:
        async with _acquire_llm_slot(rds, max_llm_slots):
            await run_service.execute_connection(repos, connection_id, force=force)
        return

    t0 = time.monotonic()
    headers = {"User-Agent": "ai-webscraper/0.1", **resource.headers}
    resp = await http_client.request(resource.http_method, resource.url, headers=headers)
    resp.raise_for_status()
    raw_data = resp.text

    content_hash = hashlib.sha256(raw_data.encode("utf-8")).hexdigest()
    changed = force or (content_hash != conn.last_hash)

    if not changed:
        duration_ms = int((time.monotonic() - t0) * 1000)
        await repos.connections.update(
            conn.id, ConnectionUpdate(last_hash=content_hash, last_checked_at=utcnow())
        )
        await repos.runs.create(
            ExtractionRunCreate(
                connection_id=conn.id,
                status=RunStatus.UNCHANGED,
                mode_used=conn.mode,
                content_hash=content_hash,
                duration_ms=duration_ms,
                llm_called=False,
            )
        )
        return

    try:
        result = run_declarative_extractor(
            json.loads(active_extractor.code), raw_data, target_schema=schema.json_schema
        )
        if validate_against_schema(result, schema.json_schema):
            raise ValueError("Validation failed")
    except Exception:
        async with _acquire_llm_slot(rds, max_llm_slots):
            await run_service.execute_connection(repos, connection_id, force=force)
        return

    duration_ms = int((time.monotonic() - t0) * 1000)
    await repos.connections.update(
        conn.id, ConnectionUpdate(last_hash=content_hash, last_checked_at=utcnow())
    )
    await repos.runs.create(
        ExtractionRunCreate(
            connection_id=conn.id,
            status=RunStatus.SUCCESS,
            mode_used=conn.mode,
            content_hash=content_hash,
            structured_output=result,
            duration_ms=duration_ms,
            llm_called=False,
        )
    )


async def _handle_job(
    job: JobPayload,
    http_client: httpx.AsyncClient,
    rds: Redis,
    max_llm_slots: int,
    sem: asyncio.Semaphore,
) -> None:
    try:
        async for repos in get_repos():
            await _execute_tuned(repos, http_client, rds, max_llm_slots, job.connection_id, job.force)
            break
    except Exception:
        logger.exception("Job failed for %s", job.connection_id)
    finally:
        sem.release()


async def main(concurrency: int, llm_slots: int) -> None:
    if settings.storage_backend == "postgres":
        from app.repositories.postgres.db import init_db

        await init_db()

    queue = get_queue()
    rds = Redis.from_url(settings.redis_url, decode_responses=True)
    sem = asyncio.Semaphore(concurrency)
    tasks: set[asyncio.Task] = set()
    limits = httpx.Limits(max_connections=100, max_keepalive_connections=50)
    logger.info("Tuned worker started (concurrency=%d, global_llm_slots=%d)", concurrency, llm_slots)

    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True, limits=limits) as http_client:
        try:
            while True:
                await sem.acquire()
                job = await queue.dequeue(timeout_seconds=5)
                if job is None:
                    sem.release()
                    continue
                task = asyncio.create_task(_handle_job(job, http_client, rds, llm_slots, sem))
                tasks.add(task)
                task.add_done_callback(tasks.discard)
        except (KeyboardInterrupt, asyncio.CancelledError):
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            await rds.aclose()
            await queue.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--concurrency", type=int, default=8)
    parser.add_argument("--llm-slots", type=int, default=2)
    args = parser.parse_args()
    asyncio.run(main(args.concurrency, args.llm_slots))
