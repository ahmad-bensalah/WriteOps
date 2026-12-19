"""Live stream, worker side (Step 10, handbook §15): send events to Redis.

    worker --PUBLISH--> Redis channel "tokens:{article_id}" --> API (routers/stream.py) --> browser

One event = JSON {"type": ..., "data": {...}}
    node   {"node": "write", "status": "started" | "done"}   progress
    token  {"t": " The"}                                       a piece of the draft
    done   {"status": "DRAFT_READY"}                           the draft is saved -> stream ends
    error  {"status": "FAILED", "message": "..."}              the run failed     -> stream ends

Redis pub/sub keeps nothing: an event is delivered only to who is listening at that moment.
That is fine here: at `done` the browser loads the full saved draft from the API anyway.

If Redis is down, nothing breaks: the publisher logs it once and stops sending for this run.
The article is still written and saved.
"""

import json
import logging

import redis.asyncio as aioredis
from redis.exceptions import RedisError

from app.config import get_settings

log = logging.getLogger("agent.streaming")

REDIS_DOWN = (RedisError, OSError)   # connection refused, timeout, ...


def channel(article_id: str) -> str:
    return f"tokens:{article_id}"


def new_redis() -> aioredis.Redis:
    """Redis client with a short timeout: a dead Redis must fail fast, not block the AI."""
    timeout = get_settings().stream_redis_timeout_seconds
    return aioredis.from_url(get_settings().redis_url, decode_responses=True,
                             socket_timeout=timeout, socket_connect_timeout=timeout)


class StreamPublisher:
    """Sends the events of one run of one article. Never raises."""

    def __init__(self, redis: aioredis.Redis, article_id: str):
        self.redis = redis
        self.article_id = article_id
        self.broken = False   # True after the first Redis error: stop trying for this run

    async def node(self, name: str, status: str) -> None:
        await self.publish("node", {"node": name, "status": status})

    async def token(self, text: str) -> None:   # given to the write node as on_token
        await self.publish("token", {"t": text})

    async def done(self, status: str) -> None:
        await self.publish("done", {"status": status})

    async def error(self, message: str) -> None:
        await self.publish("error", {"status": "FAILED", "message": message})

    async def publish(self, event_type: str, data: dict) -> None:
        if self.broken:
            return
        try:
            await self.redis.publish(channel(self.article_id),
                                     json.dumps({"type": event_type, "data": data}))
        except REDIS_DOWN as e:
            self.broken = True
            log.warning("redis unavailable: no live stream for this run (the draft is still saved)",
                        extra={"article_id": self.article_id, "error": str(e)})
