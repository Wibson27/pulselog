"""WebSocket endpoint — real-time event stream for dashboards.

Clients connect via WebSocket and receive events as they flow through
the system. This is NOT polling — the server pushes events to the client
the instant they arrive.

Under the hood:
  The processor publishes to a Redis pub/sub channel per project.
  This WebSocket handler subscribes to that channel and forwards
  messages to the connected client.

  Client ◄── WebSocket ◄── Query Service ◄── Redis Pub/Sub ◄── Processor
"""

from __future__ import annotations

import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from shared.config import get_settings
from shared import db as db_mod
from shared.models import Project

router = APIRouter(tags=["realtime"])


@router.websocket("/ws/events/{api_key}")
async def realtime_events(websocket: WebSocket, api_key: str):
    """WebSocket endpoint for real-time event streaming.

    Connect with: ws://host:8012/ws/events/{project_api_key}

    Messages are JSON objects:
    {
        "event": "page_view",
        "actor_id": "user_123",
        "properties": {"url": "/pricing"},
        "timestamp": "2024-01-15T10:00:05Z"
    }
    """
    # Verify API key before accepting the connection
    project_id = await _verify_api_key(api_key)
    if project_id is None:
        await websocket.close(code=4001, reason="Invalid API key")
        return

    await websocket.accept()

    # Subscribe to the project's Redis pub/sub channel
    import redis.asyncio as aioredis

    settings = get_settings()
    redis_client = aioredis.from_url(settings.redis_url, decode_responses=True)
    pubsub = redis_client.pubsub()
    channel = f"pulselog:realtime:{project_id}"
    await pubsub.subscribe(channel)

    try:
        while True:
            message = await pubsub.get_message(
                ignore_subscribe_messages=True, timeout=1.0
            )
            if message and message["type"] == "message":
                await websocket.send_text(message["data"])
            else:
                # Send heartbeat ping to detect disconnected clients
                try:
                    await websocket.send_json({"type": "heartbeat"})
                except Exception:
                    break
    except WebSocketDisconnect:
        pass
    finally:
        await pubsub.unsubscribe(channel)
        await redis_client.aclose()


async def _verify_api_key(api_key: str) -> int | None:
    """Verify project API key and return project ID."""
    if db_mod.AsyncSessionLocal is None:
        return None

    async with db_mod.AsyncSessionLocal() as session:
        stmt = select(Project).where(Project.api_key == api_key)
        result = await session.execute(stmt)
        project = result.scalar_one_or_none()
        return project.id if project else None
