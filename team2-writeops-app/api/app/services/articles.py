"""Business rules for articles: status machine, ownership, versions, events.

    QUEUED -> GENERATING -> DRAFT_READY -> IN_REVIEW -> APPROVED -> PUBLISHED
                  |                          |  ^
                  v                          v  | (journalist edits)
               FAILED -> (retry) QUEUED   CHANGES_REQUESTED

    regenerate: DRAFT_READY / IN_REVIEW / CHANGES_REQUESTED -> QUEUED (the agent rewrites)

Every write: change the article + save a version (if text) + write the event to the outbox,
all in ONE transaction (commit at the end). Either everything is saved, or nothing.
"""

import difflib
import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Article, ArticleVersion, Feedback, User
from app.problems import Problem
from app.repositories import articles as repo
from app.schemas.articles import DraftUpdate, FeedbackIn, PressReleaseIn, ReviewIn
from app.services import classifier, events

# --- status machine -----------------------------------------------------------------------
# action -> (statuses it is allowed from, status after)
TRANSITIONS: dict[str, tuple[set[str], str]] = {
    "start_generation": ({"QUEUED"}, "GENERATING"),          # agent worker (Step 8)
    "draft_ready": ({"GENERATING"}, "DRAFT_READY"),           # agent worker (Step 8)
    "fail": ({"QUEUED", "GENERATING"}, "FAILED"),             # agent worker (Step 8)
    "retry": ({"FAILED"}, "QUEUED"),
    "open": ({"DRAFT_READY"}, "IN_REVIEW"),
    "edit": ({"DRAFT_READY", "IN_REVIEW", "CHANGES_REQUESTED"}, "IN_REVIEW"),
    "approve": ({"IN_REVIEW"}, "APPROVED"),
    "request_changes": ({"IN_REVIEW"}, "CHANGES_REQUESTED"),
    "publish": ({"APPROVED"}, "PUBLISHED"),
    "regenerate": ({"DRAFT_READY", "IN_REVIEW", "CHANGES_REQUESTED"}, "QUEUED"),
}

# feedback is possible once there is a draft to judge
FEEDBACK_STATUSES = {"DRAFT_READY", "IN_REVIEW", "CHANGES_REQUESTED", "APPROVED", "PUBLISHED"}

WRITER_ROLES = ("journalist", "editor", "admin")   # may submit / edit own articles
REVIEWER_ROLES = ("editor", "admin")              # may approve / publish / read all


def next_status(current: str, action: str) -> str:
    allowed_from, target = TRANSITIONS[action]
    if current not in allowed_from:
        raise Problem(409, f"cannot {action.replace('_', ' ')} an article in status {current}; "
                           f"allowed from: {', '.join(sorted(allowed_from))}.")
    return target


def _move(article: Article, action: str) -> None:
    article.status = next_status(article.status, action)
    article.lock_version += 1


def word_count(text: str) -> int:
    return len(text.split())


def edit_ratio(original: str | None, final: str | None) -> float:
    """0.0 = unchanged, 1.0 = completely rewritten (Team 3 uses it to judge drafts)."""
    if not original or final is None:
        return 0.0
    return round(1 - difflib.SequenceMatcher(None, original, final).ratio(), 3)


# --- access -------------------------------------------------------------------------------
async def load_for(db: AsyncSession, user: User, article_id: str) -> Article:
    """Load an article the user may see. Not found and "not yours" both give 404 (no leak)."""
    article = await repo.get(db, article_id)
    if article is None or (user.role not in REVIEWER_ROLES and article.owner_id != user.id):
        raise Problem(404, f"article {article_id} not found")
    return article


def require_owner(user: User, article: Article) -> None:
    if article.owner_id != user.id and user.role != "admin":
        raise Problem(403, "only the article owner can do this")


def check_if_match(article: Article, if_match: str | None) -> None:
    """Optimistic locking: the client must send the version it read (ETag) back in If-Match."""
    if if_match is None:
        raise Problem(428, "send the article's ETag in the If-Match header")
    sent = if_match.strip().removeprefix("W/").strip('"')
    if sent != str(article.lock_version):
        raise Problem(412, f"article is now at version {article.lock_version}, you sent {sent}; "
                           "reload it and apply your edit again.")


# --- actions ------------------------------------------------------------------------------
async def submit(db: AsyncSession, user: User, pr: PressReleaseIn,
                 idem_key: str | None) -> tuple[Article, bool]:
    """Create the article (QUEUED) + press-release.received event. Returns (article, created)."""
    if idem_key:
        existing = await repo.get_by_idempotency_key(db, user.id, idem_key)
        if existing:
            return existing, False
    article = Article(
        article_id=f"article-{uuid.uuid4()}",
        owner_id=user.id, status="QUEUED", source_type="press_release",
        title=pr.title, source_text=pr.body, language=pr.language,
        target_length_words=pr.target_length_words, section=pr.section,
        idempotency_key=idem_key,
        current_execution_id=uuid.uuid4().hex,  # 32 hex chars = also a valid Langfuse trace id
    )
    db.add(article)
    events.press_release_received(db, article)
    try:
        await db.commit()
    except IntegrityError:  # two identical requests at the same moment: keep the first
        await db.rollback()
        existing = await repo.get_by_idempotency_key(db, user.id, idem_key or "")
        if existing is None:
            raise
        return existing, False
    return article, True


async def open_if_owner(db: AsyncSession, user: User, article: Article) -> None:
    """The owner opening a fresh draft moves it to IN_REVIEW (handbook §9 lifecycle)."""
    if article.status == "DRAFT_READY" and article.owner_id == user.id:
        _move(article, "open")
        await db.commit()


async def save_draft(db: AsyncSession, user: User, article: Article, update: DraftUpdate,
                     if_match: str | None) -> ArticleVersion:
    require_owner(user, article)
    check_if_match(article, if_match)
    _move(article, "edit")
    version = ArticleVersion(article_id=article.article_id, kind="edited", body=update.body,
                             word_count=word_count(update.body), created_by=user.id)
    db.add(version)  # a NEW row each time: earlier versions are never overwritten
    await db.commit()
    return version


async def review(db: AsyncSession, user: User, article: Article, data: ReviewIn) -> None:
    _move(article, "approve" if data.decision == "approve" else "request_changes")
    article.review_note = data.comment  # shown to the journalist on the article page
    generated = await repo.latest_version(db, article.article_id, "generated")
    latest = await repo.latest_version(db, article.article_id)
    events.article_reviewed(
        db, article, review_id=events.new_id(), reviewer_id=str(user.id),
        decision=data.decision, notes=data.comment,
        edit_ratio=edit_ratio(generated and generated.body, latest and latest.body))
    await db.commit()


async def publish(db: AsyncSession, user: User, article: Article) -> ArticleVersion:
    _move(article, "publish")
    latest = await repo.latest_version(db, article.article_id)
    if latest is None:
        raise Problem(409, "article has no text to publish")
    version = ArticleVersion(article_id=article.article_id, kind="published", body=latest.body,
                             word_count=latest.word_count, created_by=user.id)
    db.add(version)
    await db.flush()  # gives version.version_id
    events.article_published(db, article, version_id=str(version.version_id),
                             published_by=str(user.id), word_count=version.word_count,
                             prompt_version=await repo.writer_prompt_version(
                                 db, article.current_execution_id))
    await db.commit()
    return version


async def retry(db: AsyncSession, user: User, article: Article) -> None:
    require_owner(user, article)
    _move(article, "retry")
    article.error = None
    events.press_release_received(db, article, retry_of=str(article.lock_version))
    await db.commit()


async def regenerate(db: AsyncSession, user: User, article: Article,
                     instructions: str | None) -> None:
    """Ask the agent to rewrite the draft (Step 8). A rewrite is a NEW execution (new id =
    new Langfuse trace), so its cost, claims and draft are kept apart from the first one."""
    require_owner(user, article)
    previous = article.current_execution_id
    _move(article, "regenerate")
    article.current_execution_id = uuid.uuid4().hex
    article.error = None
    events.regeneration_requested(db, article, previous_execution_id=previous,
                                  instructions=instructions, requested_by=str(user.id))
    await db.commit()


async def suggested_tags(db: AsyncSession, article: Article) -> list[dict]:
    """For the feedback form: the classifier's guess on AI draft -> current text (Step 12)."""
    generated = await repo.latest_version(db, article.article_id, "generated")
    latest = await repo.latest_version(db, article.article_id)
    return await classifier.suggest_tags(generated and generated.body, latest and latest.body)


async def add_feedback(db: AsyncSession, user: User, article: Article,
                       data: FeedbackIn) -> Feedback:
    if article.status not in FEEDBACK_STATUSES:
        raise Problem(409, f"no draft to give feedback on yet (status {article.status})")
    generated = await repo.latest_version(db, article.article_id, "generated")
    latest = await repo.latest_version(db, article.article_id)
    tags = list(dict.fromkeys(data.correction_tags))  # remove duplicate tags, keep order
    # Step 12: what Team 4's classifier guessed (kept next to the human's tags: Team 3/4 compare
    # them). 500 ms max; down -> [] and Team 3 reprocesses later (handbook §13.3)
    auto_tags = await classifier.suggest_tags(generated and generated.body, latest and latest.body)
    fb = Feedback(article_id=article.article_id, reviewer_id=user.id, rating=data.rating,
                  comment=data.comment, correction_tags=tags, auto_tags=auto_tags,
                  original_text=generated and generated.body,
                  edited_text=latest and latest.body)
    db.add(fb)
    await db.flush()
    events.feedback_received(
        db, article, feedback_id=str(fb.feedback_id), reviewer_id=str(user.id),
        rating=fb.rating, tags=tags, auto_tags=auto_tags, comment=fb.comment,
        original_text=fb.original_text, edited_text=fb.edited_text,
        prompt_version=await repo.writer_prompt_version(db, article.current_execution_id))
    await db.commit()
    return fb
