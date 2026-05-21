"""SQLAlchemy models — shared database schema.

All services connect to the same Postgres database.
The gateway writes users/projects, the processor writes events/metrics,
the query service reads everything. This is pragmatic for a small system.
In a larger system, each service would own its own database (database-per-service).

Tables:
  users          — authentication (gateway owns)
  projects       — analytics projects with API keys (gateway owns)
  events         — raw event log (processor writes, query reads)
  metric_buckets — pre-aggregated time-series (processor writes, query reads)
"""

from __future__ import annotations

import datetime
import uuid

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    public_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)

    # Project-level API key for event ingestion
    # Different from user JWT — this is sent with events, not with auth requests
    api_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    api_key_prefix: Mapped[str] = mapped_column(String(12), nullable=False)

    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Event(Base):
    """Raw event log — high-volume write table.

    The processor inserts events here after consuming from Redis Streams.
    The query service reads from here for detailed event queries.
    For time-series aggregations, the query service reads from metric_buckets instead.
    """

    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    event_name: Mapped[str] = mapped_column(String(200), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    properties: Mapped[dict] = mapped_column(JSONB, default=dict)
    timestamp: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        Index("ix_events_project_ts", "project_id", "timestamp"),
        Index("ix_events_project_name_ts", "project_id", "event_name", "timestamp"),
    )


class MetricBucket(Base):
    """Pre-aggregated metrics — the CQRS read model.

    The processor computes these from raw events in time windows.
    Instead of scanning millions of raw events for a time-series query,
    the query service reads these pre-computed buckets: O(buckets) not O(events).

    Granularity is 1 minute. The query service can roll up to hourly/daily
    by summing consecutive buckets.
    """

    __tablename__ = "metric_buckets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    event_name: Mapped[str] = mapped_column(String(200), nullable=False)
    bucket_start: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    count: Mapped[int] = mapped_column(Integer, default=0)
    unique_actors: Mapped[int] = mapped_column(Integer, default=0)

    # Aggregated property breakdowns (e.g., {"browser": {"Chrome": 5, "Firefox": 3}})
    property_counts: Mapped[dict] = mapped_column(JSONB, default=dict)

    __table_args__ = (
        Index(
            "ix_metric_buckets_lookup",
            "project_id",
            "event_name",
            "bucket_start",
            unique=True,
        ),
    )
