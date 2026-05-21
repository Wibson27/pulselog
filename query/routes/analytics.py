"""Analytics query routes — time-series and breakdowns.

These read from the CQRS read model (metric_buckets):
- Time-series: count/unique over time for a specific event
- Breakdown: top events by count in a time range

Reading from metric_buckets is O(buckets) not O(events).
A query for "page_view count per hour over 30 days" reads ~720 rows
instead of scanning millions of raw events.
"""

from __future__ import annotations

import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from query.deps import get_session
from shared.models import MetricBucket, Project
from shared.schemas import (
    BreakdownResponse,
    EventBreakdown,
    MetricBucket as MetricBucketSchema,
    TimeSeriesResponse,
)

router = APIRouter(prefix="/analytics", tags=["analytics"])


async def _get_project_id(
    x_api_key: str = Header(..., alias="X-API-Key"),
    session: AsyncSession = Depends(get_session),
) -> int:
    stmt = select(Project).where(Project.api_key == x_api_key)
    result = await session.execute(stmt)
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")
    return project.id


@router.get("/timeseries", response_model=TimeSeriesResponse)
async def get_timeseries(
    event: str = Query(..., description="Event name"),
    start: datetime.datetime = Query(..., description="Start time (ISO 8601)"),
    end: datetime.datetime = Query(..., description="End time (ISO 8601)"),
    granularity: str = Query("hour", description="Granularity: minute, hour, day"),
    session: AsyncSession = Depends(get_session),
    project_id: int = Depends(_get_project_id),
):
    """Get time-series metrics for a specific event.

    Reads from metric_buckets (1-minute granularity) and rolls up
    to the requested granularity (hour/day) by summing buckets.
    """
    stmt = (
        select(MetricBucket)
        .where(
            MetricBucket.project_id == project_id,
            MetricBucket.event_name == event,
            MetricBucket.bucket_start >= start,
            MetricBucket.bucket_start < end,
        )
        .order_by(MetricBucket.bucket_start)
    )
    result = await session.execute(stmt)
    raw_buckets = list(result.scalars().all())

    # Roll up to requested granularity
    rolled = _rollup_buckets(raw_buckets, granularity)

    total_count = sum(b.count for b in rolled)
    total_unique = sum(b.unique_actors for b in rolled)

    return TimeSeriesResponse(
        event=event,
        granularity=granularity,
        buckets=rolled,
        total_count=total_count,
        total_unique_actors=total_unique,
    )


@router.get("/breakdown", response_model=BreakdownResponse)
async def get_breakdown(
    start: datetime.datetime = Query(..., description="Start time"),
    end: datetime.datetime = Query(..., description="End time"),
    limit: int = Query(10, ge=1, le=100, description="Top N events"),
    session: AsyncSession = Depends(get_session),
    project_id: int = Depends(_get_project_id),
):
    """Get top events by count in a time range."""
    stmt = (
        select(
            MetricBucket.event_name,
            func.sum(MetricBucket.count).label("total_count"),
            func.sum(MetricBucket.unique_actors).label("total_unique"),
        )
        .where(
            MetricBucket.project_id == project_id,
            MetricBucket.bucket_start >= start,
            MetricBucket.bucket_start < end,
        )
        .group_by(MetricBucket.event_name)
        .order_by(func.sum(MetricBucket.count).desc())
        .limit(limit)
    )
    result = await session.execute(stmt)
    rows = result.all()

    events = [
        EventBreakdown(event=row.event_name, count=row.total_count, unique_actors=row.total_unique)
        for row in rows
    ]
    total = sum(e.count for e in events)

    return BreakdownResponse(events=events, total_count=total)


def _rollup_buckets(
    raw_buckets: list[MetricBucket], granularity: str
) -> list[MetricBucketSchema]:
    """Roll up 1-minute buckets to the requested granularity."""
    if not raw_buckets:
        return []

    if granularity == "minute":
        return [
            MetricBucketSchema(
                bucket=b.bucket_start, count=b.count, unique_actors=b.unique_actors
            )
            for b in raw_buckets
        ]

    # Group by truncated timestamp
    from collections import defaultdict

    grouped: dict[datetime.datetime, dict] = defaultdict(
        lambda: {"count": 0, "unique_actors": 0}
    )

    for b in raw_buckets:
        key = _truncate_timestamp(b.bucket_start, granularity)
        grouped[key]["count"] += b.count
        grouped[key]["unique_actors"] += b.unique_actors

    return [
        MetricBucketSchema(bucket=ts, count=data["count"], unique_actors=data["unique_actors"])
        for ts, data in sorted(grouped.items())
    ]


def _truncate_timestamp(ts: datetime.datetime, granularity: str) -> datetime.datetime:
    """Truncate timestamp to granularity boundary."""
    if granularity == "hour":
        return ts.replace(minute=0, second=0, microsecond=0)
    elif granularity == "day":
        return ts.replace(hour=0, minute=0, second=0, microsecond=0)
    return ts
