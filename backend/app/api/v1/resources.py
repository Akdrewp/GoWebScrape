"""REST API router for Resources."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_repos
from app.domain.models import Resource, ResourceCreate, ResourceUpdate
from app.repositories.base import RepositoryBundle

router = APIRouter(prefix="/resources", tags=["resources"])

_SENSITIVE_HEADERS = {"authorization", "x-api-key", "api-key", "cookie"}


def _mask_resource(resource: Resource) -> Resource:
    if not resource.headers:
        return resource
    masked = {
        k: ("***" if k.lower() in _SENSITIVE_HEADERS else v)
        for k, v in resource.headers.items()
    }
    return resource.model_copy(update={"headers": masked})


@router.get("", response_model=list[Resource])
async def list_resources(repos: RepositoryBundle = Depends(get_repos)) -> list[Resource]:
    return [_mask_resource(r) for r in await repos.resources.list()]


@router.post("", response_model=Resource, status_code=status.HTTP_201_CREATED)
async def create_resource(
    data: ResourceCreate,
    repos: RepositoryBundle = Depends(get_repos),
) -> Resource:
    return _mask_resource(await repos.resources.create(data))


@router.get("/{resource_id}", response_model=Resource)
async def get_resource(
    resource_id: UUID,
    repos: RepositoryBundle = Depends(get_repos),
) -> Resource:
    resource = await repos.resources.get(resource_id)
    if not resource:
        raise HTTPException(status_code=404, detail="Resource not found")
    return _mask_resource(resource)


@router.put("/{resource_id}", response_model=Resource)
async def update_resource(
    resource_id: UUID,
    data: ResourceUpdate,
    repos: RepositoryBundle = Depends(get_repos),
) -> Resource:
    updated = await repos.resources.update(resource_id, data)
    if not updated:
        raise HTTPException(status_code=404, detail="Resource not found")
    return _mask_resource(updated)


@router.delete("/{resource_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_resource(
    resource_id: UUID,
    repos: RepositoryBundle = Depends(get_repos),
) -> None:
    if not await repos.resources.delete(resource_id):
        raise HTTPException(status_code=404, detail="Resource not found")
