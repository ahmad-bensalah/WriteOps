"""Step 4 integration checks: Sara's full story through the real API.

Needs: make dev-up && make migrate && make seed-users
The AI is built in Steps 6-8, so `fake_ai_draft` writes a "generated" version directly.
Every article created here is deleted at the end (with its versions, feedback and events).
"""

import os
import uuid

import pytest
from dotenv import dotenv_values
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select

from app.config import PROJECT_ROOT
from app.db import SessionLocal
from app.main import app
from app.models import Article, ArticleVersion, Feedback, Outbox

PASSWORD = os.environ.get("DEMO_USER_PASSWORD") or \
    dotenv_values(PROJECT_ROOT / ".env").get("DEMO_USER_PASSWORD")

PRESS_RELEASE = {
    "title": "Tunisia and Italy sign solar energy deal",
    "body": ("The Ministry of Energy announces that Tunisia and Italy signed today in Rome an "
             "agreement for a 200 million euro solar energy project. The project will produce "
             "500 megawatts by 2028 and create 1,200 jobs in the south of the country. "
             "\"This is a big step for green energy,\" said the Minister."),
    "language": "en",
    "target_length_words": 400,
}
created: list[str] = []


@pytest.fixture(scope="module", autouse=True)
async def cleanup():
    yield
    async with SessionLocal() as db:
        for model, col in ((Outbox, Outbox.message_key), (Feedback, Feedback.article_id),
                           (ArticleVersion, ArticleVersion.article_id),
                           (Article, Article.article_id)):
            await db.execute(delete(model).where(col.in_(created)))
        await db.commit()


async def client_for(email: str) -> AsyncClient:
    c = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    r = await c.post("/api/v1/auth/token", data={"username": email, "password": PASSWORD})
    c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    c.cookies.clear()
    return c


async def submit(c: AsyncClient, key: str | None = None) -> dict:
    headers = {"Idempotency-Key": key} if key else {}
    r = await c.post("/api/v1/press-releases", json=PRESS_RELEASE, headers=headers)
    assert r.status_code == 202, r.text
    created.append(r.json()["article_id"])
    return r.json()


async def fake_ai_draft(article_id: str, text: str) -> None:
    """Stand-in for the AI (Steps 6-8): save a generated version, status DRAFT_READY."""
    async with SessionLocal() as db:
        article = await db.get(Article, article_id)
        article.status = "DRAFT_READY"
        db.add(ArticleVersion(article_id=article_id, kind="generated", body=text,
                              word_count=len(text.split())))
        await db.commit()


async def outbox_types(article_id: str) -> list[str]:
    async with SessionLocal() as db:
        rows = await db.execute(select(Outbox.event_type).where(Outbox.message_key == article_id)
                                .order_by(Outbox.created_at))
        return list(rows.scalars())


# --------------------------------------------------------------------------------------------
async def test_submit_returns_202_and_writes_event():
    sara = await client_for("sara@writeops.dev")
    body = await submit(sara)
    assert body["status"] == "QUEUED"
    assert body["stream_url"].endswith("/stream")
    assert await outbox_types(body["article_id"]) == ["press-release.received"]


async def test_double_click_creates_one_article():
    sara = await client_for("sara@writeops.dev")
    key = str(uuid.uuid4())
    first = await submit(sara, key)
    r = await sara.post("/api/v1/press-releases", json=PRESS_RELEASE,
                        headers={"Idempotency-Key": key})
    assert r.status_code == 202
    assert r.json()["article_id"] == first["article_id"]
    assert r.headers["Idempotent-Replayed"] == "true"


async def test_short_body_is_422_problem_json():
    sara = await client_for("sara@writeops.dev")
    r = await sara.post("/api/v1/press-releases", json={**PRESS_RELEASE, "body": "too short"})
    assert r.status_code == 422
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["errors"][0]["field"] == "body"


async def test_prompt_reviewer_cannot_submit():
    lina = await client_for("lina@writeops.dev")
    r = await lina.post("/api/v1/press-releases", json=PRESS_RELEASE)
    assert r.status_code == 403


async def test_full_story_edit_review_publish_feedback():
    sara = await client_for("sara@writeops.dev")
    karim = await client_for("karim@writeops.dev")
    ali = await client_for("ali@writeops.dev")
    article_id = (await submit(sara))["article_id"]
    await fake_ai_draft(article_id, "Tunisia and Italy signed a deal. It covers 5 solar plants.")

    # Sara opens her draft -> IN_REVIEW, ETag given
    r = await sara.get(f"/api/v1/articles/{article_id}")
    assert r.status_code == 200 and r.json()["status"] == "IN_REVIEW"
    etag = r.headers["ETag"]

    # Ali (another journalist) cannot see it
    assert (await ali.get(f"/api/v1/articles/{article_id}")).status_code == 404

    # edit without If-Match -> 428; with the right one -> new edited version
    fixed = "Tunisia and Italy signed a 200 million euro solar deal."
    assert (await sara.patch(f"/api/v1/articles/{article_id}/draft",
                             json={"body": fixed})).status_code == 428
    r = await sara.patch(f"/api/v1/articles/{article_id}/draft", json={"body": fixed},
                         headers={"If-Match": etag})
    assert r.status_code == 200 and r.json()["latest_version"]["kind"] == "edited"

    # same old ETag again -> 412 (someone changed it since)
    r = await sara.patch(f"/api/v1/articles/{article_id}/draft", json={"body": "x"},
                         headers={"If-Match": etag})
    assert r.status_code == 412

    # Sara cannot approve; Karim cannot publish before approving
    assert (await sara.post(f"/api/v1/articles/{article_id}/review",
                            json={"decision": "approve"})).status_code == 403
    r = await karim.post(f"/api/v1/articles/{article_id}/publish")
    assert r.status_code == 409 and r.json()["type"].endswith("/invalid-state")

    # Karim approves, then publishes
    r = await karim.post(f"/api/v1/articles/{article_id}/review", json={"decision": "approve"})
    assert r.json()["status"] == "APPROVED"
    r = await karim.post(f"/api/v1/articles/{article_id}/publish")
    assert r.json()["status"] == "PUBLISHED"

    # Sara gives feedback
    r = await sara.post(f"/api/v1/articles/{article_id}/feedback",
                        json={"rating": 3, "correction_tags": ["factual_error"],
                              "comment": "It invented 5 solar plants."})
    assert r.status_code == 201 and r.json()["rating"] == 3

    # 3 versions kept: generated -> edited -> published
    r = await sara.get(f"/api/v1/articles/{article_id}/versions")
    assert [v["kind"] for v in r.json()] == ["generated", "edited", "published"]

    # every business change wrote its event, in order
    assert await outbox_types(article_id) == [
        "press-release.received", "article.reviewed", "article.published", "feedback.received"]


async def test_published_event_id_is_fixed_per_article():
    """T2-AC3 groundwork: article.published event_id = sha256(type + article_id)."""
    from app.services.events import event_id_for
    a = event_id_for("article.published", "article-1")
    assert a == event_id_for("article.published", "article-1")
    assert a != event_id_for("article.published", "article-2")


async def test_journalist_lists_only_own_articles():
    sara, ali = await client_for("sara@writeops.dev"), await client_for("ali@writeops.dev")
    await submit(ali)
    owners = {a["owner_id"] for a in (await sara.get("/api/v1/articles?size=100")).json()["items"]}
    me = (await sara.get("/api/v1/auth/me")).json()["id"]
    assert owners <= {me}


async def test_request_changes_keeps_the_editors_note():
    """Step 11.5: the editor's comment is saved on the article so the journalist can read it."""
    sara = await client_for("sara@writeops.dev")
    karim = await client_for("karim@writeops.dev")
    article_id = (await submit(sara))["article_id"]
    await fake_ai_draft(article_id, "Tunisia and Italy signed a deal.")
    await sara.get(f"/api/v1/articles/{article_id}")  # Sara opens her draft -> IN_REVIEW

    r = await karim.post(f"/api/v1/articles/{article_id}/review",
                         json={"decision": "request_changes", "comment": "Add the amount."})
    assert r.json()["status"] == "CHANGES_REQUESTED"
    r = await sara.get(f"/api/v1/articles/{article_id}")
    assert r.json()["review_note"] == "Add the amount."

    # Sara fixes it -> back in review; Karim approves (no comment) -> the old note is cleared
    r = await sara.patch(f"/api/v1/articles/{article_id}/draft", headers={"If-Match": r.headers["ETag"]},
                         json={"body": "Tunisia and Italy signed a 200 million euro deal."})
    assert r.json()["status"] == "IN_REVIEW"
    r = await karim.post(f"/api/v1/articles/{article_id}/review", json={"decision": "approve"})
    assert r.json()["status"] == "APPROVED" and r.json()["review_note"] is None
