"""Step 10 unit check: streaming must never stop the AI, even when Redis is down."""

import redis.asyncio as aioredis

from agent.streaming import StreamPublisher


async def test_publisher_never_raises_when_redis_is_down():
    dead = aioredis.from_url("redis://localhost:1/0", socket_connect_timeout=0.2)
    pub = StreamPublisher(dead, "article-x")
    await pub.node("write", "started")    # no exception: the AI run continues
    await pub.token("Hello")
    await pub.done("DRAFT_READY")
    assert pub.broken                     # it stopped trying after the first error
