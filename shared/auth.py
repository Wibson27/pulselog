"""JWT authentication and password hashing — shared across all services.

Every service that needs to verify a user's identity imports from here.
The gateway issues tokens (login), other services only verify them.

JWT mechanics:
  A JWT is three Base64url-encoded segments separated by dots:
    header.payload.signature

  header:  {"alg": "HS256", "typ": "JWT"}
  payload: {"sub": "user_id", "exp": 1705312000, ...}
  signature: HMAC-SHA256(base64(header) + "." + base64(payload), secret)

  Verification: recompute the signature with the shared secret and compare.
  If the payload was tampered with, the signature won't match.
  The secret never leaves the server — it's in the env var.

Password hashing:
  bcrypt is a key derivation function designed to be SLOW — ~100ms per hash.
  This is intentional: if an attacker steals the DB, brute-forcing bcrypt
  at 10 hashes/second takes centuries. SHA-256 at billions/second takes minutes.
  bcrypt includes a random salt in the output, so identical passwords
  produce different hashes. The salt is stored as part of the hash string.
"""

from __future__ import annotations

import datetime

import bcrypt
import jwt

from shared.config import get_settings


# ── Password hashing ────────────────────────────────────────────────


def hash_password(password: str) -> str:
    """Hash a password with bcrypt. Returns the hash as a string."""
    salt = bcrypt.gensalt(rounds=12)
    hashed = bcrypt.hashpw(password.encode("utf-8"), salt)
    return hashed.decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    """Verify a password against its bcrypt hash."""
    return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))


# ── JWT tokens ───────────────────────────────────────────────────────


def create_access_token(user_id: int, email: str) -> str:
    """Create a signed JWT with user identity in the payload."""
    settings = get_settings()
    now = datetime.datetime.now(datetime.timezone.utc)
    payload = {
        "sub": str(user_id),
        "email": email,
        "iat": now,
        "exp": now + datetime.timedelta(minutes=settings.jwt_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict:
    """Decode and verify a JWT. Raises jwt.InvalidTokenError on failure."""
    settings = get_settings()
    return jwt.decode(
        token,
        settings.jwt_secret,
        algorithms=[settings.jwt_algorithm],
    )
