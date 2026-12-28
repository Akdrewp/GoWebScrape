"""REST API router for Target Schemas."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_repos
from app.domain.models import SchemaCreate, SchemaDef, SchemaUpdate
from app.repositories.base import RepositoryBundle

router = APIRouter(prefix="/schemas", tags=["schemas"])


@router.get("", response_model=list[SchemaDef])
async def list_schemas(repos: RepositoryBundle = Depends(get_repos)) -> list[SchemaDef]:
    return await repos.schemas.list()


@router.post("", response_model=SchemaDef, status_code=status.HTTP_201_CREATED)
async def create_schema(
    data: SchemaCreate,
    repos: RepositoryBundle = Depends(get_repos),
) -> SchemaDef:
    return await repos.schemas.create(data)


@router.get("/{schema_id}", response_model=SchemaDef)
async def get_schema(
    schema_id: UUID,
    repos: RepositoryBundle = Depends(get_repos),
) -> SchemaDef:
    schema = await repos.schemas.get(schema_id)
    if not schema:
        raise HTTPException(status_code=404, detail="Schema not found")
    return schema


@router.put("/{schema_id}", response_model=SchemaDef)
async def update_schema(
    schema_id: UUID,
    data: SchemaUpdate,
    repos: RepositoryBundle = Depends(get_repos),
) -> SchemaDef:
    updated = await repos.schemas.update(schema_id, data)
    if not updated:
        raise HTTPException(status_code=404, detail="Schema not found")
    return updated


@router.delete("/{schema_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_schema(
    schema_id: UUID,
    repos: RepositoryBundle = Depends(get_repos),
) -> None:
    if not await repos.schemas.delete(schema_id):
        raise HTTPException(status_code=404, detail="Schema not found")
