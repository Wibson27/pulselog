"""Root conftest — set test env vars before anything imports config."""

from __future__ import annotations

import os

import pytest


@pytest.fixture(scope="session", autouse=True)
def _set_test_env():
    defaults = {
        "PULSELOG_DB_HOST": "localhost",
        "PULSELOG_DB_PORT": "5436",
        "PULSELOG_DB_NAME": "pulselog_test",
        "PULSELOG_DB_USER": "pulselog",
        "PULSELOG_DB_PASSWORD": "pulselog",
        "PULSELOG_REDIS_URL": "redis://localhost:6383/0",
        "PULSELOG_JWT_SECRET": "test-secret-key-for-testing-only",
        "PULSELOG_JWT_ALGORITHM": "HS256",
        "PULSELOG_JWT_EXPIRE_MINUTES": "60",
    }
    for key, value in defaults.items():
        os.environ.setdefault(key, value)
