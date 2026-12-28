"""PostgreSQL implementations of the abstract repository Protocols."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import (
    Connection,
    ConnectionCreate,
    ConnectionUpdate,
    ExtractionMode,
    ExtractionRun,
    ExtractionRunCreate,
    Extractor,
    ExtractorCreate,
    LLMProvider,
    LLMProviderCreate,
    LLMProviderUpdate,
    ProviderType,
    Resource,
    ResourceCreate,
    ResourceUpdate,
    RunStatus,
    SchemaCreate,
    SchemaDef,
    SchemaUpdate,
    utcnow,
)
from app.repositories.postgres.orm import (
    ConnectionORM,
    ExtractionRunORM,
    ExtractorORM,
    LLMProviderORM,
    ResourceORM,
    SchemaORM,
)


def _to_provider(row: LLMProviderORM) -> LLMProvider:
    return LLMProvider(
        id=row.id,
        name=row.name,
        provider_type=ProviderType(row.provider_type),
        model_name=row.model_name,
        base_url=row.base_url,
        api_key=row.api_key,
        temperature=row.temperature,
        timeout_seconds=row.timeout_seconds,
        is_default=row.is_default,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_schema(row: SchemaORM) -> SchemaDef:
    return SchemaDef(
        id=row.id,
        name=row.name,
        description=row.description,
        json_schema=row.json_schema,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_resource(row: ResourceORM) -> Resource:
    return Resource(
        id=row.id,
        name=row.name,
        url=row.url,
        http_method=row.http_method,
        headers=row.headers or {},
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_connection(row: ConnectionORM) -> Connection:
    return Connection(
        id=row.id,
        name=row.name,
        resource_id=row.resource_id,
        schema_id=row.schema_id,
        llm_provider_id=row.llm_provider_id,
        mode=ExtractionMode(row.mode),
        schedule_interval_seconds=row.schedule_interval_seconds,
        enabled=row.enabled,
        last_hash=row.last_hash,
        last_checked_at=row.last_checked_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_extractor(row: ExtractorORM) -> Extractor:
    return Extractor(
        id=row.id,
        connection_id=row.connection_id,
        version=row.version,
        code=row.code,
        is_active=row.is_active,
        created_at=row.created_at,
    )


def _to_run(row: ExtractionRunORM) -> ExtractionRun:
    return ExtractionRun(
        id=row.id,
        connection_id=row.connection_id,
        status=RunStatus(row.status),
        mode_used=ExtractionMode(row.mode_used),
        content_hash=row.content_hash,
        structured_output=row.structured_output,
        error_message=row.error_message,
        duration_ms=row.duration_ms,
        llm_called=row.llm_called,
        created_at=row.created_at,
    )


class PostgresLLMProviderRepo:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list(self) -> list[LLMProvider]:
        rows = (await self._session.scalars(select(LLMProviderORM))).all()
        return [_to_provider(r) for r in rows]

    async def get(self, provider_id: UUID) -> LLMProvider | None:
        row = await self._session.get(LLMProviderORM, provider_id)
        return _to_provider(row) if row else None

    async def get_default(self) -> LLMProvider | None:
        row = await self._session.scalar(
            select(LLMProviderORM).where(LLMProviderORM.is_default.is_(True))
        )
        if not row:
            row = await self._session.scalar(select(LLMProviderORM).limit(1))
        return _to_provider(row) if row else None

    async def create(self, data: LLMProviderCreate) -> LLMProvider:
        if data.is_default:
            await self._session.execute(update(LLMProviderORM).values(is_default=False))
        row = LLMProviderORM(**data.model_dump())
        self._session.add(row)
        await self._session.commit()
        await self._session.refresh(row)
        return _to_provider(row)

    async def update(self, provider_id: UUID, data: LLMProviderUpdate) -> LLMProvider | None:
        row = await self._session.get(LLMProviderORM, provider_id)
        if not row:
            return None
        updates = data.model_dump(exclude_unset=True)
        if updates.get("is_default"):
            await self._session.execute(update(LLMProviderORM).values(is_default=False))
        for k, v in updates.items():
            setattr(row, k, v)
        row.updated_at = utcnow()
        await self._session.commit()
        await self._session.refresh(row)
        return _to_provider(row)

    async def delete(self, provider_id: UUID) -> bool:
        row = await self._session.get(LLMProviderORM, provider_id)
        if not row:
            return False
        await self._session.delete(row)
        await self._session.commit()
        return True


class PostgresSchemaRepo:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list(self) -> list[SchemaDef]:
        rows = (await self._session.scalars(select(SchemaORM))).all()
        return [_to_schema(r) for r in rows]

    async def get(self, schema_id: UUID) -> SchemaDef | None:
        row = await self._session.get(SchemaORM, schema_id)
        return _to_schema(row) if row else None

    async def create(self, data: SchemaCreate) -> SchemaDef:
        row = SchemaORM(**data.model_dump())
        self._session.add(row)
        await self._session.commit()
        await self._session.refresh(row)
        return _to_schema(row)

    async def update(self, schema_id: UUID, data: SchemaUpdate) -> SchemaDef | None:
        row = await self._session.get(SchemaORM, schema_id)
        if not row:
            return None
        for k, v in data.model_dump(exclude_unset=True).items():
            setattr(row, k, v)
        row.updated_at = utcnow()
        await self._session.commit()
        await self._session.refresh(row)
        return _to_schema(row)

    async def delete(self, schema_id: UUID) -> bool:
        row = await self._session.get(SchemaORM, schema_id)
        if not row:
            return False
        await self._session.delete(row)
        await self._session.commit()
        return True


class PostgresResourceRepo:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list(self) -> list[Resource]:
        rows = (await self._session.scalars(select(ResourceORM))).all()
        return [_to_resource(r) for r in rows]

    async def get(self, resource_id: UUID) -> Resource | None:
        row = await self._session.get(ResourceORM, resource_id)
        return _to_resource(row) if row else None

    async def create(self, data: ResourceCreate) -> Resource:
        row = ResourceORM(**data.model_dump())
        self._session.add(row)
        await self._session.commit()
        await self._session.refresh(row)
        return _to_resource(row)

    async def update(self, resource_id: UUID, data: ResourceUpdate) -> Resource | None:
        row = await self._session.get(ResourceORM, resource_id)
        if not row:
            return None
        for k, v in data.model_dump(exclude_unset=True).items():
            setattr(row, k, v)
        row.updated_at = utcnow()
        await self._session.commit()
        await self._session.refresh(row)
        return _to_resource(row)

    async def delete(self, resource_id: UUID) -> bool:
        row = await self._session.get(ResourceORM, resource_id)
        if not row:
            return False
        await self._session.delete(row)
        await self._session.commit()
        return True


class PostgresConnectionRepo:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list(self, enabled_only: bool = False) -> list[Connection]:
        stmt = select(ConnectionORM)
        if enabled_only:
            stmt = stmt.where(ConnectionORM.enabled.is_(True))
        rows = (await self._session.scalars(stmt)).all()
        return [_to_connection(r) for r in rows]

    async def get(self, connection_id: UUID) -> Connection | None:
        row = await self._session.get(ConnectionORM, connection_id)
        return _to_connection(row) if row else None

    async def create(self, data: ConnectionCreate) -> Connection:
        row = ConnectionORM(**data.model_dump())
        self._session.add(row)
        await self._session.commit()
        await self._session.refresh(row)
        return _to_connection(row)

    async def update(self, connection_id: UUID, data: ConnectionUpdate) -> Connection | None:
        row = await self._session.get(ConnectionORM, connection_id)
        if not row:
            return None
        for k, v in data.model_dump(exclude_unset=True).items():
            setattr(row, k, v)
        row.updated_at = utcnow()
        await self._session.commit()
        await self._session.refresh(row)
        return _to_connection(row)

    async def delete(self, connection_id: UUID) -> bool:
        row = await self._session.get(ConnectionORM, connection_id)
        if not row:
            return False
        await self._session.delete(row)
        await self._session.commit()
        return True


class PostgresExtractorRepo:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_active(self, connection_id: UUID) -> Extractor | None:
        row = await self._session.scalar(
            select(ExtractorORM)
            .where(ExtractorORM.connection_id == connection_id, ExtractorORM.is_active.is_(True))
            .order_by(desc(ExtractorORM.version))
            .limit(1)
        )
        return _to_extractor(row) if row else None

    async def list_for_connection(self, connection_id: UUID) -> list[Extractor]:
        rows = (
            await self._session.scalars(
                select(ExtractorORM)
                .where(ExtractorORM.connection_id == connection_id)
                .order_by(desc(ExtractorORM.version))
            )
        ).all()
        return [_to_extractor(r) for r in rows]

    async def save_new_active(self, data: ExtractorCreate) -> Extractor:
        await self._session.execute(
            update(ExtractorORM)
            .where(ExtractorORM.connection_id == data.connection_id)
            .values(is_active=False)
        )
        max_ver = await self._session.scalar(
            select(func.max(ExtractorORM.version)).where(
                ExtractorORM.connection_id == data.connection_id
            )
        )
        row = ExtractorORM(
            connection_id=data.connection_id,
            version=(max_ver or 0) + 1,
            code=data.code,
            is_active=True,
        )
        self._session.add(row)
        await self._session.commit()
        await self._session.refresh(row)
        return _to_extractor(row)


class PostgresRunRepo:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, data: ExtractionRunCreate) -> ExtractionRun:
        row = ExtractionRunORM(**data.model_dump())
        self._session.add(row)
        await self._session.commit()
        await self._session.refresh(row)
        return _to_run(row)

    async def list_for_connection(
        self, connection_id: UUID, limit: int = 50, offset: int = 0
    ) -> list[ExtractionRun]:
        rows = (
            await self._session.scalars(
                select(ExtractionRunORM)
                .where(ExtractionRunORM.connection_id == connection_id)
                .order_by(desc(ExtractionRunORM.created_at))
                .offset(offset)
                .limit(limit)
            )
        ).all()
        return [_to_run(r) for r in rows]

    async def get_latest_successful(self, connection_id: UUID) -> ExtractionRun | None:
        row = await self._session.scalar(
            select(ExtractionRunORM)
            .where(
                ExtractionRunORM.connection_id == connection_id,
                ExtractionRunORM.status.in_([RunStatus.SUCCESS.value, RunStatus.HEALED.value]),
            )
            .order_by(desc(ExtractionRunORM.created_at))
            .limit(1)
        )
        return _to_run(row) if row else None


class PostgresRepositoryBundle:
    def __init__(self, session: AsyncSession) -> None:
        self.llm_providers = PostgresLLMProviderRepo(session)
        self.schemas = PostgresSchemaRepo(session)
        self.resources = PostgresResourceRepo(session)
        self.connections = PostgresConnectionRepo(session)
        self.extractors = PostgresExtractorRepo(session)
        self.runs = PostgresRunRepo(session)
