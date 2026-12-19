"""Who is calling. The registry trusts the AI application's access tokens.

Same secret (JWT_SECRET), same claims: sub = user id, role, type = "access".
Get a token from the app: POST http://localhost:8000/api/v1/auth/token (see RUNBOOK.md).
AUTH_DISABLED=1 reads X-Actor / X-Role headers instead: local demo only.
"""

from __future__ import annotations

from dataclasses import dataclass

import jwt
from fastapi import Header, HTTPException

from shared.config import get_settings


@dataclass(frozen=True)
class Actor:
    id: str
    role: str


def current_actor(
    authorization: str | None = Header(default=None),
    x_actor: str | None = Header(default=None),
    x_role: str | None = Header(default=None),
) -> Actor:
    settings = get_settings()
    if settings.auth_disabled:
        if not x_actor or not x_role:
            raise HTTPException(401, "AUTH_DISABLED: send X-Actor and X-Role headers")
        return Actor(x_actor, x_role)
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "missing bearer token")
    if not settings.jwt_secret:
        raise HTTPException(500, "JWT_SECRET is not set")
    try:
        claims = jwt.decode(authorization[7:], settings.jwt_secret, algorithms=["HS256"])
    except jwt.InvalidTokenError as e:
        raise HTTPException(401, f"invalid token: {type(e).__name__}") from None
    if claims.get("type") != "access":
        raise HTTPException(401, "wrong token type")
    return Actor(str(claims["sub"]), str(claims.get("role", "")))
