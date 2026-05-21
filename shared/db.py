"""Database engine factories — async for API services, sync for processor."""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session, sessionmaker

from shared.config import get_settings

_async_engine = None
_sync_engine = None
AsyncSessionLocal: async_sessionmaker[AsyncSession] | None = None
SyncSessionLocal: sessionmaker[Session] | None = None


def init_async_db() -> None:
    global _async_engine, AsyncSessionLocal
    settings = get_settings()
    _async_engine = create_async_engine(settings.database_url, echo=False, pool_size=10)
    AsyncSessionLocal = async_sessionmaker(_async_engine, expire_on_commit=False)


def init_sync_db() -> None:
    global _sync_engine, SyncSessionLocal
    settings = get_settings()
    _sync_engine = create_engine(settings.sync_database_url, echo=False, pool_size=5)
    SyncSessionLocal = sessionmaker(_sync_engine, expire_on_commit=False)


def get_async_engine():
    return _async_engine
