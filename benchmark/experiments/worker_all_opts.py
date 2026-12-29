"""Experiment 4: ALL 3 optimizations combined (in-worker concurrency + HTTP pool + batched DB).

Run from repo root:
    PYTHONPATH=backend QUEUE_BACKEND=redis .venv/bin/python benchmark/experiments/worker_all_opts.py --concurrency 16
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import time
from uuid import UUID

import httpx
from sqlalchemy import select

from app.api.deps import get_queue, get_repos
from app.config import settings
from app.domain.models import ExtractionMode, RunStatus, utcnow
from app.queue.base import JobPayload
from app.repositories.postgres.db import SessionLocal, init_db
from app.repositories.postgres.orm import (
    ConnectionORM,
    ExtractionRunORM,
    ExtractorORM,
    ResourceORM,
    SchemaORM,
)
from app.services.extractor import run_declarative_extractor
from app.services.pipeline import run_service
from app.services.validator import validate_against_schema

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("worker_all_opts")


async def _execute_all_opts(
    http_client: httpx.AsyncClient,
    connection_id: UUID,
    force: bool,
) -> None:
    async with SessionLocal() as session:
        stmt = (
            select(ConnectionORM, ResourceORM, SchemaORM, ExtractorORM)
            .join(ResourceORM, ConnectionORM.resource_id == ResourceORM.id)
            .join(SchemaORM, ConnectionORM.schema_id == SchemaORM.id)
            .outerjoin(
                ExtractorORM,
                (ExtractorORM.connection_id == ConnectionORM.id) & (ExtractorORM.is_active.is_(True)),
            )
            .where(ConnectionORM.id == connection_id)
        )
        row = (await session.execute(stmt)).first()
        if not row:
            return
        conn, resource, schema, active_extractor = row

        if conn.mode != ExtractionMode.EXTRACTOR.value or active_extractor is None:
            async for repos in get_repos():
                await run_service.execute_connection(repos, connection_id, force=force)
                break
            return

        t0 = time.monotonic()
        headers = {"User-Agent": "ai-webscraper/0.1", **(resource.headers or {})}
        resp = await http_client.request(resource.http_method, resource.url, headers=headers)
        resp.raise_for_status()
        raw_data = resp.text

        content_hash = hashlib.sha256(raw_data.encode("utf-8")).hexdigest()
        changed = force or (content_hash != conn.last_hash)

        if not changed:
            status = RunStatus.UNCHANGED.value
            output = None
        else:
            try:
                output = run_declarative_extractor(json.loads(active_extractor.code), raw_data)
                if validate_against_schema(output, schema.json_schema):
                    raise ValueError("Validation failed")
                status = RunStatus.SUCCESS.value
            except Exception:
                async for repos in get_repos():
                    await run_service.execute_connection(repos, connection_id, force=force)
                    break
                return

        duration_ms = int((time.monotonic() - t0) * 1000)
        now = utcnow()
        conn.last_hash = content_hash
        conn.last_checked_at = now
        conn.updated_at = now
        session.add(
            ExtractionRunORM(
                connection_id=conn.id,
                status=status,
                mode_used=conn.mode,
                content_hash=content_hash,
                structured_output=output,
                duration_ms=duration_ms,
                llm_called=False,
            )
        )
        await session.commit()


async def _handle_job(
    job: JobPayload,
    http_client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
) -> None:
    try:
        await _execute_all_opts(http_client, job.connection_id, job.force)
    except Exception:
        logger.exception("Job failed for %s", job.connection_id)
    finally:
        sem.release()


async def main(concurrency: int) -> None:
    if settings.storage_backend == "postgres":
        await init_db()

    queue = get_queue()
    sem = asyncio.Semaphore(concurrency)
    tasks: set[asyncio.Task] = set()
    limits = httpx.Limits(max_connections=100, max_keepalive_connections=50)
    logger.info("All-opts worker started (concurrency=%d + HTTP pool + batched DB)", concurrency)

    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True, limits=limits) as http_client:
        try:
            while True:
                await sem.acquire()
                job = await queue.dequeue(timeout_seconds=5)
                if job is None:
                    sem.release()
                    continue
                task = asyncio.create_task(_handle_job(job, http_client, sem))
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
