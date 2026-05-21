"""Redis Streams helpers — publish and consume events.

Redis Streams is NOT pub/sub. Key differences:

  Pub/sub:
  - Fire-and-forget. If no subscriber is listening, the message is lost.
  - No persistence. No replay.

  Streams:
  - Messages are persisted in an append-only log.
  - Consumer groups allow multiple consumers to share work.
  - Each message is acknowledged after processing (at-least-once delivery).
  - You can replay from any position in the stream.

  This is what makes it suitable for event processing: if the processor
  crashes, it can restart and pick up where it left off. No events lost.

Consumer group mechanics:
  XGROUP CREATE stream_name group_name $ MKSTREAM
    → Creates a consumer group starting from the latest message

  XREADGROUP GROUP group_name consumer_name COUNT 100 BLOCK 5000 STREAMS stream_name >
    → Read up to 100 NEW messages, block for 5 seconds if none available
    → The ">" means "only messages never delivered to this group"

  XACK stream_name group_name message_id
    → Acknowledge that this message has been processed
    → Without ACK, Redis considers it pending and can redeliver on crash
"""

from __future__ import annotations

import json
import datetime

import redis
import redis.asyncio as aioredis

from shared.config import get_settings


# ── Publish (used by collector) ──────────────────────────────────────


async def publish_event(
    redis_client: aioredis.Redis,
    project_id: int,
    event_name: str,
    actor_id: str | None,
    properties: dict,
    timestamp: datetime.datetime,
) -> str:
    """Publish a single event to the Redis Stream. Returns the stream message ID."""
    settings = get_settings()

    payload = {
        "project_id": str(project_id),
        "event_name": event_name,
        "actor_id": actor_id or "",
        "properties": json.dumps(properties),
        "timestamp": timestamp.isoformat(),
    }

    message_id = await redis_client.xadd(settings.stream_name, payload)
    return message_id


# ── Consume (used by processor) ─────────────────────────────────────


def ensure_consumer_group(redis_client: redis.Redis) -> None:
    """Create the consumer group if it doesn't exist.

    MKSTREAM creates the stream if it doesn't exist yet.
    '$' means start consuming from new messages only (not historical).
    '0' would mean start from the beginning of the stream.
    """
    settings = get_settings()
    try:
        redis_client.xgroup_create(
            settings.stream_name,
            settings.consumer_group,
            id="0",
            mkstream=True,
        )
    except redis.ResponseError as e:
        if "BUSYGROUP" not in str(e):
            raise
        # Group already exists — this is fine


def read_batch(
    redis_client: redis.Redis,
    consumer_name: str,
    count: int = 100,
    block_ms: int = 5000,
) -> list[tuple[str, dict]]:
    """Read a batch of messages from the stream via consumer group.

    Returns list of (message_id, data) tuples.
    Uses XREADGROUP with ">" to get only new (unacknowledged) messages.
    """
    settings = get_settings()
    results = redis_client.xreadgroup(
        groupname=settings.consumer_group,
        consumername=consumer_name,
        streams={settings.stream_name: ">"},
        count=count,
        block=block_ms,
    )

    if not results:
        return []

    # results = [(stream_name, [(msg_id, data), ...])]
    messages = []
    for _stream_name, entries in results:
        for msg_id, data in entries:
            messages.append((msg_id, data))
    return messages


def ack_messages(redis_client: redis.Redis, message_ids: list[str]) -> None:
    """Acknowledge processed messages so Redis doesn't redeliver them."""
    if not message_ids:
        return
    settings = get_settings()
    redis_client.xack(settings.stream_name, settings.consumer_group, *message_ids)


def parse_stream_event(data: dict) -> dict:
    """Parse a Redis Stream message back into a structured event dict."""
    return {
        "project_id": int(data["project_id"]),
        "event_name": data["event_name"],
        "actor_id": data["actor_id"] if data["actor_id"] else None,
        "properties": json.loads(data["properties"]),
        "timestamp": datetime.datetime.fromisoformat(data["timestamp"]),
    }
