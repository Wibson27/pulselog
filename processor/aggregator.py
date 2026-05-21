"""Time-windowed aggregation — the analytics engine.

This is the core logic of the processor. It takes raw events and
computes time-bucketed metrics:

  Input (stream of events):
    {"event": "page_view", "timestamp": "10:00:05", "actor_id": "user_1"}
    {"event": "page_view", "timestamp": "10:00:12", "actor_id": "user_2"}
    {"event": "signup",    "timestamp": "10:00:30", "actor_id": "user_3"}

  Output (1-minute buckets):
    {"event": "page_view", "bucket": "10:00:00", "count": 2, "unique_actors": 2}
    {"event": "signup",    "bucket": "10:00:00", "count": 1, "unique_actors": 1}

The aggregator maintains in-memory state for the current window.
When the window is flushed (either by time or batch size), the
aggregated buckets are persisted to the metric_buckets table.

This is a testable, pure-logic module — no I/O, no database, no Redis.
"""

from __future__ import annotations

import datetime
from collections import defaultdict
from dataclasses import dataclass, field


@dataclass
class BucketKey:
    """Unique identifier for a metric bucket."""

    project_id: int
    event_name: str
    bucket_start: datetime.datetime

    def __hash__(self) -> int:
        return hash((self.project_id, self.event_name, self.bucket_start))

    def __eq__(self, other) -> bool:
        if not isinstance(other, BucketKey):
            return False
        return (
            self.project_id == other.project_id
            and self.event_name == other.event_name
            and self.bucket_start == other.bucket_start
        )


@dataclass
class BucketState:
    """In-memory state for a single metric bucket."""

    count: int = 0
    actor_ids: set = field(default_factory=set)
    property_counts: dict = field(default_factory=lambda: defaultdict(lambda: defaultdict(int)))

    @property
    def unique_actors(self) -> int:
        return len(self.actor_ids)


class EventAggregator:
    """Accumulates events into time-bucketed metrics.

    Usage:
        agg = EventAggregator(bucket_seconds=60)
        agg.add_event(project_id=1, event_name="page_view", ...)
        agg.add_event(...)
        buckets = agg.flush()  # returns list of completed buckets
    """

    def __init__(self, bucket_seconds: int = 60) -> None:
        self._bucket_seconds = bucket_seconds
        self._buckets: dict[BucketKey, BucketState] = {}

    def add_event(
        self,
        project_id: int,
        event_name: str,
        timestamp: datetime.datetime,
        actor_id: str | None = None,
        properties: dict | None = None,
    ) -> None:
        """Add a single event to the appropriate bucket."""
        bucket_start = self._truncate_to_bucket(timestamp)
        key = BucketKey(
            project_id=project_id,
            event_name=event_name,
            bucket_start=bucket_start,
        )

        if key not in self._buckets:
            self._buckets[key] = BucketState()

        state = self._buckets[key]
        state.count += 1

        if actor_id:
            state.actor_ids.add(actor_id)

        # Aggregate top-level string properties for breakdowns
        if properties:
            for prop_key, prop_val in properties.items():
                if isinstance(prop_val, str) and len(prop_val) <= 100:
                    state.property_counts[prop_key][prop_val] += 1

    def flush(self) -> list[dict]:
        """Flush all accumulated buckets and reset state.

        Returns a list of dicts ready for database upsert:
        [
            {
                "project_id": 1,
                "event_name": "page_view",
                "bucket_start": datetime,
                "count": 42,
                "unique_actors": 15,
                "property_counts": {"browser": {"Chrome": 30, "Firefox": 12}},
            },
            ...
        ]
        """
        results = []
        for key, state in self._buckets.items():
            results.append(
                {
                    "project_id": key.project_id,
                    "event_name": key.event_name,
                    "bucket_start": key.bucket_start,
                    "count": state.count,
                    "unique_actors": state.unique_actors,
                    "property_counts": {
                        k: dict(v) for k, v in state.property_counts.items()
                    },
                }
            )
        self._buckets.clear()
        return results

    @property
    def bucket_count(self) -> int:
        """Number of active buckets in memory."""
        return len(self._buckets)

    @property
    def event_count(self) -> int:
        """Total events accumulated across all buckets."""
        return sum(s.count for s in self._buckets.values())

    def _truncate_to_bucket(self, ts: datetime.datetime) -> datetime.datetime:
        """Truncate timestamp to the start of its bucket.

        For 60-second buckets: 10:00:35 → 10:00:00, 10:01:15 → 10:01:00
        """
        epoch = ts.timestamp()
        bucket_epoch = (epoch // self._bucket_seconds) * self._bucket_seconds
        return datetime.datetime.fromtimestamp(bucket_epoch, tz=ts.tzinfo or datetime.timezone.utc)
