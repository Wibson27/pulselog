"""Gateway dependencies — session and JWT auth."""

from __future__ import annotations

from fastapi import Depends, Header, HTTPException, status

import jwt as pyjwt

from shared.auth import decode_access_token
from shared import db as db_mod
from sqlalchemy.ext.asyncio import AsyncSession


async def get_session():
    assert db_mod.AsyncSessionLocal is not None
    async with db_mod.AsyncSessionLocal() as session:
        async with session.begin():
            yield session


async def get_current_user_id(
    authorization: str = Header(...),
) -> int:
    """Extract and verify user ID from Bearer token."""
    if not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization header must start with 'Bearer '",
        )

    token = authorization[7:]
    try:
        payload = decode_access_token(token)
        return int(payload["sub"])
    except pyjwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired",
        )
    except (pyjwt.InvalidTokenError, KeyError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
        )
