"""Live stream, API side (Step 10, handbook §15): Server-Sent Events.

GET /api/v1/articles/{id}/stream      owner or editor/admin      Content-Type: text/event-stream

The browser opens it right after the 202 of POST /press-releases and receives:

    event: node    data: {"node": "extract", "status": "started"}
    event: token   data: {"t": " The"}
    event: done    data: {"status": "DRAFT_READY"}      <- then the stream closes

How: SUBSCRIBE to the Redis channel tokens:{id} and forward every message (the worker publishes
them, agent/streaming.py). If the article is not being generated any more, we just send `done`.
After `done`, the browser loads the saved draft with GET /api/v1/articles/{id}.

Auth: the browser's EventSource cannot send an Authorization header, so the token is also
accepted from the `access_token` cookie (app/security.py).
"""

import json

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from agent.streaming import REDIS_DOWN, channel, new_redis
from app.config import get_settings
from app.db import get_db
from app.models import User
from app.problems import Problem
from app.security import require_role
from app.services import articles as service

router = APIRouter(prefix="/api/v1/articles", tags=["stream"])

can_read = require_role(*service.WRITER_ROLES)

_redis = None


def get_redis():
    """One Redis client for the whole API process."""
    global _redis
    if _redis is None:
        _redis = new_redis()
    return _redis


@router.get("/{article_id}/stream",
            responses={200: {"content": {"text/event-stream": {}},
                             "description": "events: node, token, done, error"}})
async def stream(article_id: str, request: Request,
                 user: User = Depends(can_read), db: AsyncSession = Depends(get_db)):
    article = await service.load_for(db, user, article_id)   # 404 if not yours
    status = article.status
    await db.close()   # free the DB connection: the stream can stay open for minutes
    headers = {"X-Accel-Buffering": "no"}   # tell proxies: send each event now, don't buffer

    # 1. not being generated (draft ready, failed, ...): nothing to stream
    if status not in ("QUEUED", "GENERATING"):
        async def finished():
            yield {"event": "done", "data": json.dumps({"status": status})}
        return EventSourceResponse(finished(), headers=headers)

    # 2. being generated: forward the worker's events from Redis
    redis = get_redis()
    try:
        await redis.ping()
    except REDIS_DOWN:
        raise Problem(503, "Live stream unavailable (Redis is down). The draft is still being "
                           "written: reload the article in a moment.") from None

    async def events():
        async with redis.pubsub() as ps:
            await ps.subscribe(channel(article_id))
            while not await request.is_disconnected():
                msg = await ps.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if msg is None:
                    continue   # nothing this second: check the browser is still there
                event = json.loads(msg["data"])
                yield {"event": event["type"], "data": json.dumps(event["data"])}
                if event["type"] in ("done", "error"):
                    break

    return EventSourceResponse(events(), ping=get_settings().stream_ping_seconds,
                               headers=headers)
