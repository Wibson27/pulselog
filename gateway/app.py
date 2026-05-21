"""Gateway service — authentication and project management.

The gateway is the front door:
1. User registration and login (JWT issuance)
2. Project CRUD (create analytics projects with API keys)
3. JWT verification for downstream service requests

Other services (collector, query) verify JWTs independently using
the shared auth module and the same JWT_SECRET.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

import redis.asyncio as aioredis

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
        title="pulselog — Gateway",
        description="Authentication and project management",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(Exception)
    async def generic_error_handler(request: Request, exc: Exception):
        return JSONResponse(status_code=500, content={"detail": str(exc)})

    from gateway.routes import auth, projects

    app.include_router(auth.router)
    app.include_router(projects.router)

    @app.get("/health")
    async def health():
        return {"service": "gateway", "status": "ok"}

    return app
