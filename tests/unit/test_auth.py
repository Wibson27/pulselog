"""Unit tests for JWT authentication and password hashing."""

import time

import jwt as pyjwt
import pytest

from shared.auth import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from shared.config import get_settings


class TestPasswordHashing:
    def test_hash_not_plaintext(self):
        hashed = hash_password("mysecretpassword")
        assert hashed != "mysecretpassword"
        assert len(hashed) > 50  # bcrypt hashes are ~60 chars

    def test_hash_starts_with_bcrypt_prefix(self):
        hashed = hash_password("test")
        # bcrypt hashes start with $2b$ (the algorithm version)
        assert hashed.startswith("$2b$")

    def test_verify_correct(self):
        password = "correcthorsebatterystaple"
        hashed = hash_password(password)
        assert verify_password(password, hashed) is True

    def test_verify_wrong(self):
        hashed = hash_password("correct")
        assert verify_password("wrong", hashed) is False

    def test_same_password_different_hashes(self):
        # bcrypt includes a random salt, so same password → different hashes
        h1 = hash_password("samepassword")
        h2 = hash_password("samepassword")
        assert h1 != h2
        # But both verify against the same password
        assert verify_password("samepassword", h1)
        assert verify_password("samepassword", h2)

    def test_unicode_password(self):
        password = "p@$$w0rd_日本語"
        hashed = hash_password(password)
        assert verify_password(password, hashed) is True

    def test_empty_password_hashes(self):
        # bcrypt handles empty strings, but we validate min length in schemas
        hashed = hash_password("")
        assert verify_password("", hashed) is True


class TestJWT:
    def test_create_and_decode(self):
        token = create_access_token(user_id=42, email="test@example.com")
        payload = decode_access_token(token)
        assert payload["sub"] == "42"
        assert payload["email"] == "test@example.com"
        assert "exp" in payload
        assert "iat" in payload

    def test_different_users_different_tokens(self):
        t1 = create_access_token(user_id=1, email="a@test.com")
        t2 = create_access_token(user_id=2, email="b@test.com")
        assert t1 != t2

    def test_expired_token_rejected(self):
        settings = get_settings()
        # Create a token that's already expired
        import datetime

        payload = {
            "sub": "1",
            "email": "test@test.com",
            "exp": datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=1),
        }
        token = pyjwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
        with pytest.raises(pyjwt.ExpiredSignatureError):
            decode_access_token(token)

    def test_tampered_token_rejected(self):
        token = create_access_token(user_id=1, email="test@test.com")
        # Tamper with the payload
        tampered = token[:-5] + "XXXXX"
        with pytest.raises(pyjwt.InvalidTokenError):
            decode_access_token(tampered)

    def test_wrong_secret_rejected(self):
        settings = get_settings()
        payload = {"sub": "1", "email": "test@test.com"}
        token = pyjwt.encode(payload, "wrong-secret", algorithm=settings.jwt_algorithm)
        with pytest.raises(pyjwt.InvalidTokenError):
            decode_access_token(token)

    def test_token_contains_user_id_as_string(self):
        token = create_access_token(user_id=999, email="test@test.com")
        payload = decode_access_token(token)
        # JWT sub claim should be a string per RFC 7519
        assert payload["sub"] == "999"
        assert isinstance(payload["sub"], str)
