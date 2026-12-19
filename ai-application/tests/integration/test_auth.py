"""Step 3 integration checks: login, 401, 403 vs 200 (T2-AC6), refresh.

Needs: make dev-up && make migrate && make seed-users
"""

import os

import pytest
from dotenv import dotenv_values
from fastapi import Depends
from httpx import ASGITransport, AsyncClient

from app.config import PROJECT_ROOT
from app.main import app
from app.security import require_role

PASSWORD = os.environ.get("DEMO_USER_PASSWORD") or \
    dotenv_values(PROJECT_ROOT / ".env").get("DEMO_USER_PASSWORD")


# A small route that only editors/admins may call. In Step 4 the real
# POST /articles/{id}/review uses exactly the same require_role("editor", "admin").
@app.get("/test-only/editor-action", include_in_schema=False)
async def _editor_action(user=Depends(require_role("editor", "admin"))):
    return {"ok": True, "by": user.email}


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def login(client: AsyncClient, email: str, password: str = PASSWORD):
    return await client.post("/api/v1/auth/token", data={"username": email, "password": password})


async def test_login_ok_returns_token_and_cookies(client):
    r = await login(client, "sara@writeops.dev")
    assert r.status_code == 200
    assert r.json()["token_type"] == "bearer"
    assert "refresh_token" in r.cookies and "access_token" in r.cookies


async def test_wrong_password_is_401(client):
    r = await login(client, "sara@writeops.dev", "wrong-password")
    assert r.status_code == 401


async def test_me_without_token_is_401(client):
    assert (await client.get("/api/v1/auth/me")).status_code == 401


async def test_me_returns_user_without_password(client):
    token = (await login(client, "karim@writeops.dev")).json()["access_token"]
    client.cookies.clear()  # use only the Authorization header here
    r = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["role"] == "editor"
    assert "password_hash" not in r.json()


@pytest.mark.parametrize("email, expected", [
    ("sara@writeops.dev", 403),   # journalist -> forbidden
    ("lina@writeops.dev", 403),   # prompt_reviewer -> forbidden
    ("karim@writeops.dev", 200),  # editor -> allowed
    ("admin@writeops.dev", 200),  # admin -> allowed
])
async def test_t2_ac6_only_editor_or_admin(client, email, expected):
    token = (await login(client, email)).json()["access_token"]
    r = await client.get("/test-only/editor-action", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == expected


async def test_refresh_gives_new_access_token(client):
    await login(client, "sara@writeops.dev")  # sets the refresh cookie on the client
    r = await client.post("/api/v1/auth/refresh")
    assert r.status_code == 200 and r.json()["access_token"]


async def test_logout_then_refresh_is_401(client):
    await login(client, "sara@writeops.dev")
    assert (await client.post("/api/v1/auth/logout")).status_code == 204
    client.cookies.clear()
    assert (await client.post("/api/v1/auth/refresh")).status_code == 401
