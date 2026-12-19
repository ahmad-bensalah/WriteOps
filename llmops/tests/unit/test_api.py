import copy

import jwt
import pytest
from fastapi.testclient import TestClient

from registry import main
from shared.config import get_settings

SECRET = "test-secret-not-real-0123456789abcdef"


@pytest.fixture
def client(monkeypatch, sessions, store):
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("AUTH_DISABLED", "0")
    get_settings.cache_clear()

    def db():
        with sessions() as session:
            yield session

    main.app.dependency_overrides[main.get_db] = db
    main.app.dependency_overrides[main.get_store] = lambda: store
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()
    get_settings.cache_clear()


def bearer(sub, role, kind="access"):
    token = jwt.encode({"sub": sub, "role": role, "type": kind}, SECRET, algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}


def test_api_flow_with_app_tokens(client, store):
    content = copy.deepcopy(store.read("article-writer", 1))
    content["messages"][0]["content"] += "Copy every number exactly.\n"
    r = client.post(
        "/api/v1/prompts/article-writer/candidates",
        json={"content": content},
        headers=bearer("alice", "prompt_reviewer"),
    )
    assert r.status_code == 201, r.text
    cid = r.json()["candidate_id"]

    report = {"gates_passed": True, "gates": {"G1": True}, "dataset": {"cases": 1}}
    r = client.post(
        f"/api/v1/prompts/article-writer/candidates/{cid}/evaluate",
        json=report,
        headers=bearer("ci", "admin"),
    )
    assert r.json()["gates_passed"] is True

    own = client.post(
        f"/api/v1/prompts/article-writer/candidates/{cid}/approve",
        json={"decision": "approve"},
        headers=bearer("alice", "prompt_reviewer"),
    )
    assert own.status_code == 403
    ok = client.post(
        f"/api/v1/prompts/article-writer/candidates/{cid}/approve",
        json={"decision": "approve"},
        headers=bearer("bob", "prompt_reviewer"),
    )
    assert ok.json()["status"] == "APPROVED"

    r = client.post(
        f"/api/v1/prompts/article-writer/candidates/{cid}/promote",
        json={"label": "staging"},
        headers=bearer("bob", "prompt_reviewer"),
    )
    assert r.json() == {
        "prompt_name": "article-writer",
        "label": "staging",
        "version": 2,
        "previous_version": 1,
    }
    labels = client.get("/api/v1/prompts/article-writer").json()["labels"]
    assert labels["staging"] == 2 and labels["production"] == 1
    assert len(client.get("/api/v1/prompts/article-writer/audit").json()) == 1


def test_refresh_token_and_missing_token_are_refused(client):
    url = "/api/v1/prompts/article-writer/candidates"
    assert client.post(url, json={"content": {}}).status_code == 401
    refresh = bearer("bob", "prompt_reviewer", kind="refresh")
    assert client.post(url, json={"content": {}}, headers=refresh).status_code == 401
