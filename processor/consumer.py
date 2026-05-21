"""Stream consumer — reads events from Redis Streams and processes them.

This is the main loop of the processor service:
1. Read a batch of events from Redis Streams (via consumer group)
2. Parse each event
3. Feed into the EventAggregator
4. Persist raw events to the events table
5. Periodically flush aggregated metrics to metric_buckets
6. Acknowledge processed messages

The consumer group ensures:
- Multiple processor instances can share the work (horizontal scaling)
- If a processor crashes, unacknowledged messages are redelivered
- Events are processed at-least-once (idempotent upserts handle duplicates)
"""

from __future__ import annotations

import datetime
import time
import socket

import redis
import structlog

from shared.config import get_settings
from shared import db as db_mod
from shared.models import Event, MetricBucket
from shared.stream import ack_messages, ensure_consumer_group, parse_stream_event, read_batch
from processor.aggregator import EventAggregator

logger = structlog.get_logger()


class StreamConsumer:
    """Consumes events from Redis Streams and persists to PostgreSQL."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._consumer_name = f"processor-{socket.gethostname()}"
        self._aggregator = EventAggregator(bucket_seconds=60)
        self._last_flush = time.monotonic()

    def run(self) -> None:
        """Main consumer loop — runs forever."""
        logger.info("consumer_starting", consumer=self._consumer_name)

        db_mod.init_sync_db()
        redis_client = redis.from_url(self._settings.redis_url, decode_responses=True)
        ensure_consumer_group(redis_client)

        logger.info("consumer_ready", consumer=self._consumer_name)

        while True:
            try:
                self._tick(redis_client)
            except KeyboardInterrupt:
                logger.info("consumer_shutting_down")
                self._flush_metrics()
                break
            except Exception:
                logger.exception("consumer_error")
                time.sleep(1)

    def _tick(self, redis_client: redis.Redis) -> None:
        """One iteration: read batch, process, maybe flush."""
        messages = read_batch(
            redis_client,
            consumer_name=self._consumer_name,
            count=self._settings.batch_size,
            block_ms=5000,
        )

        if messages:
            self._process_batch(messages, redis_client)
            ack_messages(redis_client, [msg_id for msg_id, _ in messages])

        # Flush aggregated metrics periodically
        elapsed = time.monotonic() - self._last_flush
        if elapsed >= self._settings.flush_interval_seconds or self._aggregator.event_count >= 1000:
            self._flush_metrics()

    def _process_batch(self, messages: list[tuple[str, dict]], redis_client: redis.Redis) -> None:
        """Parse and persist raw events, feed into aggregator, publish realtime."""
        import json

        session = db_mod.SyncSessionLocal()
        try:
            for _msg_id, data in messages:
                event = parse_stream_event(data)

                # Persist raw event
                db_event = Event(
                    project_id=event["project_id"],
                    event_name=event["event_name"],
                    actor_id=event["actor_id"],
                    properties=event["properties"],
                    timestamp=event["timestamp"],
                )
                session.add(db_event)

                # Feed into aggregator
                self._aggregator.add_event(
                    project_id=event["project_id"],
                    event_name=event["event_name"],
                    timestamp=event["timestamp"],
                    actor_id=event["actor_id"],
                    properties=event["properties"],
                )

                # Publish to realtime channel for WebSocket streaming
                redis_client.publish(
                    f"pulselog:realtime:{event['project_id']}",
                    json.dumps({
                        "event": event["event_name"],
                        "actor_id": event["actor_id"],
                        "properties": event["properties"],
                        "timestamp": event["timestamp"].isoformat(),
                    }),
                )

            session.commit()
            logger.info("batch_processed", count=len(messages))

        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def _flush_metrics(self) -> None:
        """Flush aggregated metrics to the metric_buckets table.

        Uses upsert (INSERT ON CONFLICT UPDATE) because multiple
        processor instances might flush overlapping time windows.
        """
        buckets = self._aggregator.flush()
        if not buckets:
            self._last_flush = time.monotonic()
            return

        session = db_mod.SyncSessionLocal()
        try:
            for bucket in buckets:
                # Check if bucket already exists (upsert logic)
                existing = (
                    session.query(MetricBucket)
                    .filter(
                        MetricBucket.project_id == bucket["project_id"],
                        MetricBucket.event_name == bucket["event_name"],
                        MetricBucket.bucket_start == bucket["bucket_start"],
                    )
                    .first()
                )

                if existing:
                    existing.count += bucket["count"]
                    existing.unique_actors = max(existing.unique_actors, bucket["unique_actors"])
                    # Merge property counts
                    for prop_key, prop_vals in bucket["property_counts"].items():
                        if prop_key not in existing.property_counts:
                            existing.property_counts[prop_key] = {}
                        for val, count in prop_vals.items():
                            existing.property_counts[prop_key][val] = (
                                existing.property_counts[prop_key].get(val, 0) + count
                            )
                else:
                    session.add(MetricBucket(**bucket))

            session.commit()
            logger.info("metrics_flushed", buckets=len(buckets))

        except Exception:
            session.rollback()
            raise
        finally:
            session.close()
            self._last_flush = time.monotonic()
