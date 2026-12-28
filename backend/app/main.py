"""FastAPI application entrypoint with lifespan (DB init + scheduler) and v1 routers."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.deps import get_queue, get_repos
from app.api.v1 import connections, llm_providers, resources, schemas
from app.config import settings


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    if settings.storage_backend == "postgres":
        from app.repositories.postgres.db import init_db

        await init_db()

    scheduler = None
    if settings.queue_backend == "inline":
        try:
            from app.services.scheduler import SchedulerService

            scheduler = SchedulerService(get_repos, queue=get_queue())
            await scheduler.start()
        except ImportError:
            scheduler = None

    app.state.scheduler = scheduler
    yield
    if scheduler is not None:
        scheduler.shutdown()
    await get_queue().close()


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

API_PREFIX = "/api/v1"
app.include_router(llm_providers.router, prefix=API_PREFIX)
app.include_router(schemas.router, prefix=API_PREFIX)
app.include_router(resources.router, prefix=API_PREFIX)
app.include_router(connections.router, prefix=API_PREFIX)


@app.get(f"{API_PREFIX}/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
