"""Project routes — create and manage analytics projects.

Each project gets its own API key for event ingestion.
The API key is different from the user JWT:
  - JWT: identifies WHO is making the request (user auth)
  - API key: identifies WHICH PROJECT events belong to (sent with events)

This separation means:
  - Users authenticate via JWT to manage their projects
  - Client apps send events using the project API key (no user auth needed)
  - One user can have many projects, each with its own API key
"""

from __future__ import annotations

import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gateway.deps import get_current_user_id, get_session
from shared.models import Project
from shared.schemas import ProjectCreate, ProjectRead, ProjectSummary

router = APIRouter(prefix="/projects", tags=["projects"])


def _generate_project_api_key() -> str:
    """Generate a project API key: ``pl_proj_<32 hex chars>``."""
    return f"pl_proj_{secrets.token_hex(16)}"


@router.post("", status_code=201, response_model=ProjectRead)
async def create_project(
    body: ProjectCreate,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user_id: int = Depends(get_current_user_id),
):
    """Create a new analytics project with an API key."""
    api_key = _generate_project_api_key()
    project = Project(
        public_id=uuid.uuid4(),
        user_id=user_id,
        name=body.name,
        api_key=api_key,
        api_key_prefix=api_key[:12],
    )
    session.add(project)
    await session.flush()

    # Cache API key → project_id in Redis so the collector can resolve it
    await request.app.state.redis.hset("pulselog:project_keys", api_key, str(project.id))

    return project


@router.get("", response_model=list[ProjectSummary])
async def list_projects(
    session: AsyncSession = Depends(get_session),
    user_id: int = Depends(get_current_user_id),
):
    """List all projects for the current user."""
    stmt = (
        select(Project)
        .where(Project.user_id == user_id)
        .order_by(Project.created_at.desc())
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


@router.get("/{project_id}", response_model=ProjectSummary)
async def get_project(
    project_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user_id: int = Depends(get_current_user_id),
):
    """Get project details (API key prefix only — full key shown at creation)."""
    stmt = select(Project).where(
        Project.public_id == project_id, Project.user_id == user_id
    )
    result = await session.execute(stmt)
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    return project


@router.delete("/{project_id}", status_code=204)
async def delete_project(
    project_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    user_id: int = Depends(get_current_user_id),
):
    """Delete a project and all its data."""
    stmt = select(Project).where(
        Project.public_id == project_id, Project.user_id == user_id
    )
    result = await session.execute(stmt)
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    await session.delete(project)
    await session.flush()
