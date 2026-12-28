"""REST API router for Connections, manual runs, history, latest output, and extractors."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status

from app.api.deps import get_queue, get_repos
from app.domain.models import (
    Connection,
    ConnectionCreate,
    ConnectionUpdate,
    ExtractionRun,
    Extractor,
)
from app.queue.base import JobQueue
from app.repositories.base import RepositoryBundle

router = APIRouter(prefix="/connections", tags=["connections"])


def _sync_scheduler(request: Request, conn: Connection) -> None:
    scheduler = getattr(request.app.state, "scheduler", None)
    if scheduler is not None:
        scheduler.sync_connection(conn)


def _remove_from_scheduler(request: Request, connection_id: UUID) -> None:
    scheduler = getattr(request.app.state, "scheduler", None)
    if scheduler is not None:
        scheduler.remove_connection(connection_id)


@router.get("", response_model=list[Connection])
async def list_connections(repos: RepositoryBundle = Depends(get_repos)) -> list[Connection]:
    return await repos.connections.list()


@router.post("", response_model=Connection, status_code=status.HTTP_201_CREATED)
async def create_connection(
    data: ConnectionCreate,
    request: Request,
    repos: RepositoryBundle = Depends(get_repos),
) -> Connection:
    conn = await repos.connections.create(data)
    _sync_scheduler(request, conn)
    return conn


@router.get("/{connection_id}", response_model=Connection)
async def get_connection(
    connection_id: UUID,
    repos: RepositoryBundle = Depends(get_repos),
) -> Connection:
    conn = await repos.connections.get(connection_id)
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")
    return conn


@router.put("/{connection_id}", response_model=Connection)
async def update_connection(
    connection_id: UUID,
    data: ConnectionUpdate,
    request: Request,
    repos: RepositoryBundle = Depends(get_repos),
) -> Connection:
    updated = await repos.connections.update(connection_id, data)
    if not updated:
        raise HTTPException(status_code=404, detail="Connection not found")
    _sync_scheduler(request, updated)
    return updated


@router.delete("/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_connection(
    connection_id: UUID,
    request: Request,
    repos: RepositoryBundle = Depends(get_repos),
) -> None:
    if not await repos.connections.delete(connection_id):
        raise HTTPException(status_code=404, detail="Connection not found")
    _remove_from_scheduler(request, connection_id)


@router.post("/{connection_id}/run")
async def run_connection(
    connection_id: UUID,
    response: Response,
    force: bool = Query(default=False),
    repos: RepositoryBundle = Depends(get_repos),
    queue: JobQueue = Depends(get_queue),
) -> ExtractionRun | dict[str, Any]:
    if not await repos.connections.get(connection_id):
        raise HTTPException(status_code=404, detail="Connection not found")
    try:
        run = await queue.enqueue(repos, connection_id, force=force)
        if run is None:
            response.status_code = status.HTTP_202_ACCEPTED
            return {"queued": True, "connection_id": str(connection_id), "force": force}
        return run
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{connection_id}/runs", response_model=list[ExtractionRun])
async def list_runs(
    connection_id: UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    repos: RepositoryBundle = Depends(get_repos),
) -> list[ExtractionRun]:
    if not await repos.connections.get(connection_id):
        raise HTTPException(status_code=404, detail="Connection not found")
    return await repos.runs.list_for_connection(connection_id, limit=limit, offset=offset)


@router.get("/{connection_id}/latest")
async def get_latest_output(
    connection_id: UUID,
    repos: RepositoryBundle = Depends(get_repos),
) -> dict[str, Any]:
    if not await repos.connections.get(connection_id):
        raise HTTPException(status_code=404, detail="Connection not found")
    run = await repos.runs.get_latest_successful(connection_id)
    if not run:
        raise HTTPException(status_code=404, detail="No successful runs yet")
    return {
        "run_id": str(run.id),
        "created_at": run.created_at.isoformat(),
        "status": run.status,
        "data": run.structured_output,
    }


@router.get("/{connection_id}/extractor", response_model=Extractor)
async def get_active_extractor(
    connection_id: UUID,
    repos: RepositoryBundle = Depends(get_repos),
) -> Extractor:
    if not await repos.connections.get(connection_id):
        raise HTTPException(status_code=404, detail="Connection not found")
    ext = await repos.extractors.get_active(connection_id)
    if not ext:
        raise HTTPException(status_code=404, detail="No active extractor for this connection")
    return ext
