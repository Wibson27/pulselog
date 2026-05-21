"""Shared Pydantic schemas — used across all services.

The event schema is the contract between the collector (writes) and
the processor/query (reads). Changing it requires updating all services
simultaneously — this is a fundamental microservice trade-off.
Shared schemas in a monorepo solve this: one definition, all services
import the same model, breaking changes are caught at import time.
"""

from __future__ import annotations

import datetime
import uuid

from pydantic import BaseModel, Field, field_validator


# ── Event schemas ────────────────────────────────────────────────────


class EventCreate(BaseModel):
    """A single analytics event submitted by the client."""

    event: str = Field(min_length=1, max_length=200, description="Event name, e.g. 'page_view'")
    timestamp: datetime.datetime | None = Field(
        None, description="When the event occurred. Server time if omitted."
    )
    properties: dict = Field(
        default_factory=dict, description="Arbitrary key-value properties"
    )
    actor_id: str | None = Field(
        None, max_length=200, description="User/actor identifier for unique counting"
    )

    @field_validator("event")
    @classmethod
    def event_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Event name cannot be blank")
        return v.strip()


class EventBatch(BaseModel):
    """Batch of events for high-throughput ingestion."""

    events: list[EventCreate] = Field(min_length=1, max_length=1000)


# ── Auth schemas ─────────────────────────────────────────────────────


class UserRegister(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def email_valid(cls, v: str) -> str:
        if "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("Invalid email format")
        return v.lower().strip()


class UserLogin(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int  # seconds


class UserRead(BaseModel):
    id: int
    email: str
    created_at: datetime.datetime

    model_config = {"from_attributes": True}


# ── Project schemas ──────────────────────────────────────────────────


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Project name cannot be blank")
        return v.strip()


class ProjectRead(BaseModel):
    id: int
    public_id: uuid.UUID
    name: str
    api_key: str  # Only shown once at creation
    created_at: datetime.datetime

    model_config = {"from_attributes": True}


class ProjectSummary(BaseModel):
    id: int
    public_id: uuid.UUID
    name: str
    api_key_prefix: str
    created_at: datetime.datetime

    model_config = {"from_attributes": True}


# ── Analytics response schemas ───────────────────────────────────────


class MetricBucket(BaseModel):
    """One time-bucket in a time-series response."""

    bucket: datetime.datetime
    count: int
    unique_actors: int


class TimeSeriesResponse(BaseModel):
    """Time-series metrics for a specific event."""

    event: str
    granularity: str  # minute, hour, day
    buckets: list[MetricBucket]
    total_count: int
    total_unique_actors: int


class EventBreakdown(BaseModel):
    """Count per event name."""

    event: str
    count: int
    unique_actors: int


class BreakdownResponse(BaseModel):
    """Top events by count."""

    events: list[EventBreakdown]
    total_count: int


class ErrorResponse(BaseModel):
    detail: str
