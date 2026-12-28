"""In-memory repository implementation for fast tests and DB-less development."""

from __future__ import annotations

from uuid import UUID

from app.domain.models import (
    Connection,
    ConnectionCreate,
    ConnectionUpdate,
    ExtractionRun,
    ExtractionRunCreate,
    Extractor,
    ExtractorCreate,
    LLMProvider,
    LLMProviderCreate,
    LLMProviderUpdate,
    Resource,
    ResourceCreate,
    ResourceUpdate,
    RunStatus,
    SchemaCreate,
    SchemaDef,
    SchemaUpdate,
    utcnow,
)


class MemoryLLMProviderRepo:
    def __init__(self) -> None:
        self._items: dict[UUID, LLMProvider] = {}

    async def list(self) -> list[LLMProvider]:
        return list(self._items.values())

    async def get(self, provider_id: UUID) -> LLMProvider | None:
        return self._items.get(provider_id)

    async def get_default(self) -> LLMProvider | None:
        for item in self._items.values():
            if item.is_default:
                return item
        return next(iter(self._items.values()), None)

    async def create(self, data: LLMProviderCreate) -> LLMProvider:
        if data.is_default:
            for item in self._items.values():
                item.is_default = False
        obj = LLMProvider(**data.model_dump())
        self._items[obj.id] = obj
        return obj

    async def update(self, provider_id: UUID, data: LLMProviderUpdate) -> LLMProvider | None:
        obj = self._items.get(provider_id)
        if not obj:
            return None
        updates = data.model_dump(exclude_unset=True)
        if updates.get("is_default"):
            for item in self._items.values():
                item.is_default = False
        updated = obj.model_copy(update={**updates, "updated_at": utcnow()})
        self._items[provider_id] = updated
        return updated

    async def delete(self, provider_id: UUID) -> bool:
        return self._items.pop(provider_id, None) is not None


class MemorySchemaRepo:
    def __init__(self) -> None:
        self._items: dict[UUID, SchemaDef] = {}

    async def list(self) -> list[SchemaDef]:
        return list(self._items.values())

    async def get(self, schema_id: UUID) -> SchemaDef | None:
        return self._items.get(schema_id)

    async def create(self, data: SchemaCreate) -> SchemaDef:
        obj = SchemaDef(**data.model_dump())
        self._items[obj.id] = obj
        return obj

    async def update(self, schema_id: UUID, data: SchemaUpdate) -> SchemaDef | None:
        obj = self._items.get(schema_id)
        if not obj:
            return None
        updated = obj.model_copy(
            update={**data.model_dump(exclude_unset=True), "updated_at": utcnow()}
        )
        self._items[schema_id] = updated
        return updated

    async def delete(self, schema_id: UUID) -> bool:
        return self._items.pop(schema_id, None) is not None


class MemoryResourceRepo:
    def __init__(self) -> None:
        self._items: dict[UUID, Resource] = {}

    async def list(self) -> list[Resource]:
        return list(self._items.values())

    async def get(self, resource_id: UUID) -> Resource | None:
        return self._items.get(resource_id)

    async def create(self, data: ResourceCreate) -> Resource:
        obj = Resource(**data.model_dump())
        self._items[obj.id] = obj
        return obj

    async def update(self, resource_id: UUID, data: ResourceUpdate) -> Resource | None:
        obj = self._items.get(resource_id)
        if not obj:
            return None
        updated = obj.model_copy(
            update={**data.model_dump(exclude_unset=True), "updated_at": utcnow()}
        )
        self._items[resource_id] = updated
        return updated

    async def delete(self, resource_id: UUID) -> bool:
        return self._items.pop(resource_id, None) is not None


class MemoryConnectionRepo:
    def __init__(self) -> None:
        self._items: dict[UUID, Connection] = {}

    async def list(self, enabled_only: bool = False) -> list[Connection]:
        items = list(self._items.values())
        return [c for c in items if c.enabled] if enabled_only else items

    async def get(self, connection_id: UUID) -> Connection | None:
        return self._items.get(connection_id)

    async def create(self, data: ConnectionCreate) -> Connection:
        obj = Connection(**data.model_dump())
        self._items[obj.id] = obj
        return obj

    async def update(self, connection_id: UUID, data: ConnectionUpdate) -> Connection | None:
        obj = self._items.get(connection_id)
        if not obj:
            return None
        updated = obj.model_copy(
            update={**data.model_dump(exclude_unset=True), "updated_at": utcnow()}
        )
        self._items[connection_id] = updated
        return updated

    async def delete(self, connection_id: UUID) -> bool:
        return self._items.pop(connection_id, None) is not None


class MemoryExtractorRepo:
    def __init__(self) -> None:
        self._items: list[Extractor] = []

    async def get_active(self, connection_id: UUID) -> Extractor | None:
        for item in reversed(self._items):
            if item.connection_id == connection_id and item.is_active:
                return item
        return None

    async def list_for_connection(self, connection_id: UUID) -> list[Extractor]:
        return [e for e in self._items if e.connection_id == connection_id]

    async def save_new_active(self, data: ExtractorCreate) -> Extractor:
        existing = [e for e in self._items if e.connection_id == data.connection_id]
        for item in existing:
            item.is_active = False
        next_version = max((e.version for e in existing), default=0) + 1
        obj = Extractor(
            connection_id=data.connection_id,
            version=next_version,
            code=data.code,
            is_active=True,
        )
        self._items.append(obj)
        return obj


class MemoryRunRepo:
    def __init__(self) -> None:
        self._items: list[ExtractionRun] = []

    async def create(self, data: ExtractionRunCreate) -> ExtractionRun:
        obj = ExtractionRun(**data.model_dump())
        self._items.append(obj)
        return obj

    async def list_for_connection(
        self, connection_id: UUID, limit: int = 50, offset: int = 0
    ) -> list[ExtractionRun]:
        matching = [r for r in reversed(self._items) if r.connection_id == connection_id]
        return matching[offset : offset + limit]

    async def get_latest_successful(self, connection_id: UUID) -> ExtractionRun | None:
        for run in reversed(self._items):
            if run.connection_id == connection_id and run.status in (
                RunStatus.SUCCESS,
                RunStatus.HEALED,
            ):
                return run
        return None


class MemoryRepositoryBundle:
    def __init__(self) -> None:
        self.llm_providers = MemoryLLMProviderRepo()
        self.schemas = MemorySchemaRepo()
        self.resources = MemoryResourceRepo()
        self.connections = MemoryConnectionRepo()
        self.extractors = MemoryExtractorRepo()
        self.runs = MemoryRunRepo()
