"""Login security (handbook §10).

1. Passwords : stored as an Argon2 hash, never in clear.
2. Tokens    : JWT signed with JWT_SECRET.
               access  token = 15 min, sent with every request
               refresh token = 7 days, kept in an httpOnly cookie
3. Checks    : get_current_user  -> 401 if no / bad / expired token   ("who are you?")
               require_role(...) -> 403 if the role is not allowed     ("you can't do this")
"""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import Cookie, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from pwdlib import PasswordHash
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.models import User

ALGORITHM = "HS256"
ACCESS_COOKIE = "access_token"  # also accepted as a cookie (the browser's EventSource cannot send headers)
REFRESH_COOKIE = "refresh_token"

_hasher = PasswordHash.recommended()  # Argon2
_bearer = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/token", auto_error=False)


# --- 1. passwords ------------------------------------------------------------------------
def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return _hasher.verify(password, password_hash)


# --- 2. tokens ---------------------------------------------------------------------------
def create_token(user: User, kind: str) -> str:
    """kind = "access" (15 min) or "refresh" (7 days)."""
    s = get_settings()
    life = timedelta(minutes=s.access_token_minutes) if kind == "access" \
        else timedelta(days=s.refresh_token_days)
    now = datetime.now(UTC)
    payload = {
        "sub": str(user.id),  # who
        "role": user.role,  # what they may do
        "type": kind,  # access or refresh
        "iat": now,  # issued at
        "exp": now + life,  # expires at
    }
    return jwt.encode(payload, s.jwt_secret, algorithm=ALGORITHM)


def decode_token(token: str, expected_kind: str) -> dict:
    """Return the token content, or raise 401 if it is fake, changed, expired or the wrong kind."""
    try:
        payload = jwt.decode(token, get_settings().jwt_secret, algorithms=[ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise _unauthorized("token expired") from None
    except jwt.InvalidTokenError:
        raise _unauthorized("invalid token") from None
    if payload.get("type") != expected_kind:
        raise _unauthorized("wrong token type")
    return payload


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail,
                         headers={"WWW-Authenticate": "Bearer"})


# --- 3. checks used by the routers -------------------------------------------------------
async def get_current_user(
    bearer: str | None = Depends(_bearer),
    cookie: str | None = Cookie(default=None, alias=ACCESS_COOKIE),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Who is calling? Reads the token from the Authorization header (or the cookie)."""
    token = bearer or cookie
    if not token:
        raise _unauthorized("not authenticated")
    payload = decode_token(token, "access")
    user = await db.get(User, uuid.UUID(payload["sub"]))
    if user is None:
        raise _unauthorized("user no longer exists")
    return user


def require_role(*roles: str):
    """Allow only these roles. Use: user = Depends(require_role("editor", "admin"))"""

    async def dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "forbidden")
        return user

    return dependency
