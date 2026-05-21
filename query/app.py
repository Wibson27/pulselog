"""Query service — analytics API and real-time WebSocket.

This is the CQRS read side. It reads from:
- metric_buckets table (pre-aggregated, fast) for time-series
- events table (raw, slower) for detailed event queries
- Redis pub/sub (real-time) for WebSocket streaming
"""

from __future__ import annotations

from contextlib import asynccontextmanager

import redis.asyncio as aioredis
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from shared.config import get_settings
from shared.db import init_async_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    init_async_db()
    app.state.redis = aioredis.from_url(settings.redis_url, decode_responses=True)
    yield
    await app.state.redis.aclose()


def create_app() -> FastAPI:
    app = FastAPI(
        title="pulselog — Query",
        description="Analytics queries and real-time WebSocket",
        version="0.1.0",
        lifespan=lifespan,
    )

    @app.exception_handler(Exception)
    async def generic_error_handler(request: Request, exc: Exception):
        return JSONResponse(status_code=500, content={"detail": str(exc)})

    from query.routes import analytics, realtime

    app.include_router(analytics.router)
    app.include_router(realtime.router)

    @app.get("/health")
    async def health():
        return {"service": "query", "status": "ok"}

    return app
