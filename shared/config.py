"""Shared configuration — all services read from the same env vars.

Each service imports this base config. Service-specific settings
can extend it, but the core (DB, Redis, JWT) is shared because
all services need to agree on connection strings and secrets.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    model_config = {"env_prefix": "PULSELOG_"}

    # ── Database ──────────────────────────────────────
    db_host: str = "localhost"
    db_port: int = 5436
    db_name: str = "pulselog"
    db_user: str = "pulselog"
    db_password: str = "pulselog"

    # ── Redis ─────────────────────────────────────────
    redis_url: str = "redis://localhost:6383/0"

    # ── JWT ───────────────────────────────────────────
    jwt_secret: str = "change-me-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60

    # ── Service URLs ──────────────────────────────────
    collector_url: str = "http://localhost:8011"
    query_url: str = "http://localhost:8012"

    # ── Stream processing ─────────────────────────────
    stream_name: str = "pulselog:events"
    consumer_group: str = "processors"
    batch_size: int = 100
    flush_interval_seconds: int = 10

    # ── Rate limiting ─────────────────────────────────
    default_rate_limit_rpm: int = 1000

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{self.db_user}:{self.db_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )

    @property
    def sync_database_url(self) -> str:
        return (
            f"postgresql+psycopg2://{self.db_user}:{self.db_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
