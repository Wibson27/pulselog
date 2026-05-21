"""Query service dependencies — session, project auth."""

from __future__ import annotations

from fastapi import Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from shared import db as db_mod
from shared.models import Project


async def get_session():
    assert db_mod.AsyncSessionLocal is not None
    async with db_mod.AsyncSessionLocal() as session:
        async with session.begin():
            yield session


async def resolve_project(
    x_api_key: str = Header(..., alias="X-API-Key"),
    session: AsyncSession = None,
) -> int:
    """Resolve project ID from API key.

    The query service authenticates by project API key (same as collector),
    not by user JWT. This allows dashboards to query without user login.
    """
    if session is None:
        async for s in get_session():
            session = s
            break

    stmt = select(Project).where(Project.api_key == x_api_key)
    result = await session.execute(stmt)
    project = result.scalar_one_or_none()

    if not project:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid project API key",
        )
    return project.id
