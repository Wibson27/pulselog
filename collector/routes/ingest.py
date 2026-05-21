"""Event ingestion routes — single and batch event submission.

Events are authenticated by project API key (not JWT).
This means client apps can send events without user login — they just
need the project API key issued at project creation.

The collector validates the event, resolves the project from the API key,
and publishes to Redis Streams. No database writes here.
"""

from __future__ import annotations

import datetime

from fastapi import APIRouter, Header, HTTPException, Request, status

from shared.schemas import EventBatch, EventCreate
from shared.stream import publish_event

router = APIRouter(prefix="/events", tags=["events"])


async def _resolve_project_id(request: Request, x_api_key: str) -> int:
    """Look up project by API key in Redis cache, fall back to DB.

    For simplicity in this version, we use a Redis hash as a cache.
    The gateway populates this cache when projects are created.
    """
    redis_client = request.app.state.redis

    # Check cache first
    cached = await redis_client.hget("pulselog:project_keys", x_api_key)
    if cached:
        return int(cached)

    # In production, you'd query the DB here as a fallback.
    # For now, reject unknown keys.
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid project API key",
    )


@router.post("", status_code=202)
async def ingest_event(
    body: EventCreate,
    request: Request,
    x_api_key: str = Header(..., alias="X-API-Key"),
):
    """Ingest a single event. Returns 202 — event accepted for processing."""
    project_id = await _resolve_project_id(request, x_api_key)
    redis_client = request.app.state.redis

    timestamp = body.timestamp or datetime.datetime.now(datetime.timezone.utc)

    msg_id = await publish_event(
        redis_client=redis_client,
        project_id=project_id,
        event_name=body.event,
        actor_id=body.actor_id,
        properties=body.properties,
        timestamp=timestamp,
    )

    return {"status": "accepted", "message_id": msg_id}


@router.post("/batch", status_code=202)
async def ingest_batch(
    body: EventBatch,
    request: Request,
    x_api_key: str = Header(..., alias="X-API-Key"),
):
    """Ingest a batch of events (up to 1000). Returns 202."""
    project_id = await _resolve_project_id(request, x_api_key)
    redis_client = request.app.state.redis

    now = datetime.datetime.now(datetime.timezone.utc)
    message_ids = []

    for event in body.events:
        timestamp = event.timestamp or now
        msg_id = await publish_event(
            redis_client=redis_client,
            project_id=project_id,
            event_name=event.event,
            actor_id=event.actor_id,
            properties=event.properties,
            timestamp=timestamp,
        )
        message_ids.append(msg_id)

    return {"status": "accepted", "count": len(message_ids)}
