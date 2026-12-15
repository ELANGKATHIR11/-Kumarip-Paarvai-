"""Async SQLAlchemy 2.0 engine and RLS tenant-scoped session helpers."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from backend.config import Settings, get_settings
from backend.security.tenant import apply_rls_tenant_context

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_async_engine(settings: Settings | None = None) -> AsyncEngine:
    global _engine
    if _engine is None:
        cfg = settings or get_settings()
        if not cfg.DATABASE_URL:
            raise RuntimeError("DATABASE_URL is not configured in environment.")
        _engine = create_async_engine(
            cfg.DATABASE_URL,
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=10,
            future=True,
        )
    return _engine


def get_session_factory(settings: Settings | None = None) -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_async_engine(settings),
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
    return _session_factory


async def dispose_engine() -> None:
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None


async def get_db_session() -> AsyncIterator[AsyncSession]:
    """Raw DB session for public endpoints (tenants lookup, health checks) before tenant context is known."""
    factory = get_session_factory()
    async with factory() as session:
        yield session


@asynccontextmanager
async def tenant_session_scope(tenant_id: str) -> AsyncIterator[AsyncSession]:
    """Transaction-scoped session with PostgreSQL RLS tenant context bound via SET LOCAL."""
    factory = get_session_factory()
    async with factory() as session, session.begin():
        await apply_rls_tenant_context(session, tenant_id)
        yield session
