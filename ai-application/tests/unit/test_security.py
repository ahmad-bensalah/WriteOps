"""Step 3 unit checks: password hashing and JWT tokens (no database needed)."""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi import HTTPException

from app.config import get_settings
from app.models import User
from app.security import ALGORITHM, create_token, decode_token, hash_password, verify_password

SARA = User(id=uuid.uuid4(), email="sara@writeops.dev", full_name="Sara", role="journalist",
            password_hash="x")


def test_password_is_hashed_not_stored():
    h = hash_password("sara123")
    assert h.startswith("$argon2id$") and "sara123" not in h
    assert verify_password("sara123", h)
    assert not verify_password("wrong", h)


def test_token_contains_user_and_role():
    payload = decode_token(create_token(SARA, "access"), "access")
    assert payload["sub"] == str(SARA.id)
    assert payload["role"] == "journalist"


def test_changed_token_is_refused():
    """Someone edits the role to "editor" without the secret: the signature breaks."""
    header, _, signature = create_token(SARA, "access").split(".")
    fake_body = jwt.utils.base64url_encode(
        f'{{"sub":"{SARA.id}","role":"editor","type":"access"}}'.encode()).decode()
    with pytest.raises(HTTPException) as e:
        decode_token(f"{header}.{fake_body}.{signature}", "access")
    assert e.value.status_code == 401


def test_expired_token_is_refused():
    old = datetime.now(UTC) - timedelta(minutes=20)
    token = jwt.encode({"sub": str(SARA.id), "role": "journalist", "type": "access",
                        "iat": old, "exp": old + timedelta(minutes=15)},
                       get_settings().jwt_secret, algorithm=ALGORITHM)
    with pytest.raises(HTTPException, match="expired"):
        decode_token(token, "access")


def test_refresh_token_cannot_be_used_as_access_token():
    with pytest.raises(HTTPException, match="wrong token type"):
        decode_token(create_token(SARA, "refresh"), "access")
