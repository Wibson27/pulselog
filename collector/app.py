"""Collector service — high-throughput event ingestion.

This service has ONE job: accept events and push them to Redis Streams.
It does NOT write to PostgreSQL — that's the processor's job.

This separation is the CQRS write path:
  Client → Collector → Redis Stream → Processor → PostgreSQL

The collector is stateless and horizontally scalable.
Scale it up when ingestion throughput is the bottleneck.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

import redis.asyncio as aioredis
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from shared.config import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.redis = aioredis.from_url(settings.redis_url, decode_responses=True)
    yield
    await app.state.redis.aclose()


def create_app() -> FastAPI:
    app = FastAPI(
        title="pulselog — Collector",
        description="Event ingestion service",
        version="0.1.0",
        lifespan=lifespan,
    )

    @app.exception_handler(Exception)
    async def generic_error_handler(request: Request, exc: Exception):
        return JSONResponse(status_code=500, content={"detail": str(exc)})

    from collector.routes import ingest

    app.include_router(ingest.router)

    @app.get("/health")
    async def health():
        return {"service": "collector", "status": "ok"}

    return app
