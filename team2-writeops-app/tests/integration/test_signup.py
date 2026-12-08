"""Sign-up checks (POST /api/v1/auth/register). Needs: make dev-up && make migrate."""

import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.config import get_settings
from app.db import SessionLocal
from app.main import app
from app.models import User

made: list[str] = []


@pytest.fixture(scope="module", autouse=True)
async def cleanup():
    yield
    async with SessionLocal() as db:
        await db.execute(delete(User).where(User.email.in_(made)))
        await db.commit()


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


def new_email() -> str:
    email = f"test-{uuid.uuid4().hex[:8]}@example.com"
    made.append(email)
    return email


async def test_signup_creates_a_journalist_and_signs_in(client):
    email = new_email()
    r = await client.post("/api/v1/auth/register",
                          json={"email": email.upper(), "full_name": "Nour Test",
                                "password": "long-enough-1"})
    assert r.status_code == 201, r.text
    assert "access_token" in r.cookies and "refresh_token" in r.cookies
    me = (await client.get("/api/v1/auth/me")).json()   # signed in with the new cookies
    assert me == {**me, "email": email, "full_name": "Nour Test", "role": "journalist"}


async def test_nobody_can_sign_up_as_admin(client):
    email = new_email()
    r = await client.post("/api/v1/auth/register",
                          json={"email": email, "full_name": "Sneaky", "password": "long-enough-1",
                                "role": "admin"})
    assert r.status_code == 201
    assert (await client.get("/api/v1/auth/me")).json()["role"] == "journalist"


async def test_same_email_twice_is_409(client):
    email = new_email()
    body = {"email": email, "full_name": "Twice", "password": "long-enough-1"}
    assert (await client.post("/api/v1/auth/register", json=body)).status_code == 201
    r = await client.post("/api/v1/auth/register", json=body)
    assert r.status_code == 409
    assert r.json()["title"] == "Email already used"


async def test_short_password_and_bad_email_are_422(client):
    r = await client.post("/api/v1/auth/register",
                          json={"email": "not-an-email", "full_name": "X Y", "password": "short"})
    assert r.status_code == 422


async def test_signup_can_be_closed(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "allow_signup", False)
    r = await client.post("/api/v1/auth/register",
                          json={"email": new_email(), "full_name": "Closed", "password": "long-enough-1"})
    assert r.status_code == 403
