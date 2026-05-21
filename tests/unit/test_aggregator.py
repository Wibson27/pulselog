"""Unit tests for the event aggregator — the analytics engine.

Pure functions — no I/O, no Redis, no database.
The aggregator takes events and produces time-bucketed metrics.
"""

import datetime

import pytest

from processor.aggregator import BucketKey, EventAggregator


@pytest.fixture
def aggregator():
    return EventAggregator(bucket_seconds=60)


def _ts(minute: int, second: int = 0) -> datetime.datetime:
    """Helper — create a timestamp at 2024-01-15 10:{minute}:{second} UTC."""
    return datetime.datetime(
        2024, 1, 15, 10, minute, second, tzinfo=datetime.timezone.utc
    )


class TestBucketTruncation:
    def test_truncates_to_minute(self, aggregator):
        bucket = aggregator._truncate_to_bucket(_ts(5, 35))
        assert bucket == _ts(5, 0)

    def test_exact_boundary(self, aggregator):
        bucket = aggregator._truncate_to_bucket(_ts(5, 0))
        assert bucket == _ts(5, 0)

    def test_different_minutes_different_buckets(self, aggregator):
        b1 = aggregator._truncate_to_bucket(_ts(5, 30))
        b2 = aggregator._truncate_to_bucket(_ts(6, 15))
        assert b1 != b2

    def test_same_minute_same_bucket(self, aggregator):
        b1 = aggregator._truncate_to_bucket(_ts(5, 0))
        b2 = aggregator._truncate_to_bucket(_ts(5, 59))
        assert b1 == b2

    def test_custom_bucket_size(self):
        agg = EventAggregator(bucket_seconds=300)  # 5-minute buckets
        b1 = agg._truncate_to_bucket(_ts(0, 0))
        b2 = agg._truncate_to_bucket(_ts(4, 59))
        assert b1 == b2  # Both in the same 5-minute bucket


class TestAddEvent:
    def test_single_event(self, aggregator):
        aggregator.add_event(
            project_id=1,
            event_name="page_view",
            timestamp=_ts(5, 10),
        )
        assert aggregator.event_count == 1
        assert aggregator.bucket_count == 1

    def test_same_event_same_bucket(self, aggregator):
        aggregator.add_event(1, "page_view", _ts(5, 10))
        aggregator.add_event(1, "page_view", _ts(5, 30))
        assert aggregator.event_count == 2
        assert aggregator.bucket_count == 1  # Same minute = same bucket

    def test_different_events_different_buckets(self, aggregator):
        aggregator.add_event(1, "page_view", _ts(5, 10))
        aggregator.add_event(1, "signup", _ts(5, 10))
        assert aggregator.event_count == 2
        assert aggregator.bucket_count == 2  # Different event names

    def test_different_minutes_different_buckets(self, aggregator):
        aggregator.add_event(1, "page_view", _ts(5, 10))
        aggregator.add_event(1, "page_view", _ts(6, 10))
        assert aggregator.bucket_count == 2

    def test_different_projects_different_buckets(self, aggregator):
        aggregator.add_event(1, "page_view", _ts(5, 10))
        aggregator.add_event(2, "page_view", _ts(5, 10))
        assert aggregator.bucket_count == 2


class TestUniqueActors:
    def test_count_unique(self, aggregator):
        aggregator.add_event(1, "page_view", _ts(5, 10), actor_id="user_1")
        aggregator.add_event(1, "page_view", _ts(5, 20), actor_id="user_2")
        aggregator.add_event(1, "page_view", _ts(5, 30), actor_id="user_1")  # duplicate

        buckets = aggregator.flush()
        assert len(buckets) == 1
        assert buckets[0]["count"] == 3
        assert buckets[0]["unique_actors"] == 2  # user_1 counted once

    def test_no_actor(self, aggregator):
        aggregator.add_event(1, "page_view", _ts(5, 10))
        aggregator.add_event(1, "page_view", _ts(5, 20))
        buckets = aggregator.flush()
        assert buckets[0]["unique_actors"] == 0

    def test_mixed_actors(self, aggregator):
        aggregator.add_event(1, "page_view", _ts(5, 10), actor_id="user_1")
        aggregator.add_event(1, "page_view", _ts(5, 20))  # no actor
        buckets = aggregator.flush()
        assert buckets[0]["count"] == 2
        assert buckets[0]["unique_actors"] == 1


class TestPropertyCounts:
    def test_string_properties_aggregated(self, aggregator):
        aggregator.add_event(1, "page_view", _ts(5, 10), properties={"browser": "Chrome"})
        aggregator.add_event(1, "page_view", _ts(5, 20), properties={"browser": "Firefox"})
        aggregator.add_event(1, "page_view", _ts(5, 30), properties={"browser": "Chrome"})

        buckets = aggregator.flush()
        prop_counts = buckets[0]["property_counts"]
        assert prop_counts["browser"]["Chrome"] == 2
        assert prop_counts["browser"]["Firefox"] == 1

    def test_non_string_properties_ignored(self, aggregator):
        aggregator.add_event(1, "purchase", _ts(5, 10), properties={"amount": 49.99})
        buckets = aggregator.flush()
        # Numeric values should not be in property_counts
        assert "amount" not in buckets[0]["property_counts"]

    def test_long_values_ignored(self, aggregator):
        aggregator.add_event(
            1, "page_view", _ts(5, 10), properties={"url": "x" * 101}
        )
        buckets = aggregator.flush()
        assert "url" not in buckets[0]["property_counts"]

    def test_multiple_properties(self, aggregator):
        aggregator.add_event(
            1,
            "page_view",
            _ts(5, 10),
            properties={"browser": "Chrome", "os": "Windows"},
        )
        buckets = aggregator.flush()
        assert "browser" in buckets[0]["property_counts"]
        assert "os" in buckets[0]["property_counts"]


class TestFlush:
    def test_flush_returns_all_buckets(self, aggregator):
        aggregator.add_event(1, "page_view", _ts(5, 10))
        aggregator.add_event(1, "signup", _ts(5, 10))
        aggregator.add_event(1, "page_view", _ts(6, 10))

        buckets = aggregator.flush()
        assert len(buckets) == 3

    def test_flush_clears_state(self, aggregator):
        aggregator.add_event(1, "page_view", _ts(5, 10))
        aggregator.flush()
        assert aggregator.event_count == 0
        assert aggregator.bucket_count == 0

    def test_double_flush_returns_empty(self, aggregator):
        aggregator.add_event(1, "page_view", _ts(5, 10))
        aggregator.flush()
        second = aggregator.flush()
        assert second == []

    def test_flush_bucket_structure(self, aggregator):
        aggregator.add_event(1, "page_view", _ts(5, 10), actor_id="user_1")
        buckets = aggregator.flush()

        bucket = buckets[0]
        assert "project_id" in bucket
        assert "event_name" in bucket
        assert "bucket_start" in bucket
        assert "count" in bucket
        assert "unique_actors" in bucket
        assert "property_counts" in bucket

        assert bucket["project_id"] == 1
        assert bucket["event_name"] == "page_view"
        assert bucket["count"] == 1
        assert bucket["unique_actors"] == 1

    def test_empty_aggregator_flush(self, aggregator):
        assert aggregator.flush() == []


class TestBucketKey:
    def test_equality(self):
        k1 = BucketKey(project_id=1, event_name="page_view", bucket_start=_ts(5, 0))
        k2 = BucketKey(project_id=1, event_name="page_view", bucket_start=_ts(5, 0))
        assert k1 == k2

    def test_inequality_project(self):
        k1 = BucketKey(project_id=1, event_name="page_view", bucket_start=_ts(5, 0))
        k2 = BucketKey(project_id=2, event_name="page_view", bucket_start=_ts(5, 0))
        assert k1 != k2

    def test_hashable(self):
        k = BucketKey(project_id=1, event_name="click", bucket_start=_ts(5, 0))
        d = {k: "value"}
        assert d[k] == "value"
