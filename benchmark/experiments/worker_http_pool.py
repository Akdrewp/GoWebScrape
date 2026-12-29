"""Experiment 2: Shared httpx.AsyncClient keep-alive pool ONLY (sequential 1-at-a-time).

Keeps the exact same 7 Postgres queries and sequential loop as baseline,
isolating ONLY the impact of reusing a persistent HTTP connection pool.
Run from repo root:
    PYTHONPATH=backend QUEUE_BACKEND=redis .venv/bin/python benchmark/experiments/worker_http_pool.py
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from uuid import UUID

import httpx

from app.api.deps import get_queue, get_repos
from app.config import settings
from app.domain.models import (
    ConnectionUpdate,
    ExtractionMode,
    ExtractionRunCreate,
    RunStatus,
    utcnow,
)
from app.repositories.base import RepositoryBundle
from app.services.extractor import run_declarative_extractor
from app.services.pipeline import run_service
from app.services.validator import validate_against_schema

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("worker_http_pool")


async def _execute_with_pool(
    repos: RepositoryBundle,
    http_client: httpx.AsyncClient,
    connection_id: UUID,
    force: bool,
) -> None:
    conn = await repos.connections.get(connection_id)
    if not conn:
        return
    resource = await repos.resources.get(conn.resource_id)
    schema = await repos.schemas.get(conn.schema_id)
    active_extractor = await repos.extractors.get_active(conn.id)

    # Fall back to standard RunService for cold start / LLM mode
    if not resource or not schema or conn.mode != ExtractionMode.EXTRACTOR or not active_extractor:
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
        result = run_declarative_extractor(json.loads(active_extractor.code), raw_data)
        if validate_against_schema(result, schema.json_schema):
            raise ValueError("Validation failed")
    except Exception:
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


async def main() -> None:
    if settings.storage_backend == "postgres":
        from app.repositories.postgres.db import init_db

        await init_db()

    queue = get_queue()
    limits = httpx.Limits(max_connections=100, max_keepalive_connections=50)
    logger.info("HTTP-pool worker started (sequential, shared AsyncClient)")

    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True, limits=limits) as http_client:
        try:
            while True:
                job = await queue.dequeue(timeout_seconds=5)
                if job is None:
                    continue
                async for repos in get_repos():
                    try:
                        await _execute_with_pool(repos, http_client, job.connection_id, job.force)
                    except Exception:
                        logger.exception("Job failed for %s", job.connection_id)
                    break
        except (KeyboardInterrupt, asyncio.CancelledError):
            pass
        finally:
            await queue.close()


if __name__ == "__main__":
    asyncio.run(main())
