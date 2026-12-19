"""Step 8: the worker's Kafka loop with the REAL Redpanda (fake LLM).

API -> outbox -> relay -> Redpanda -> worker loop -> agent -> database, and the offset is
committed after the draft is saved.
Needs: make dev-up && make migrate && make seed-users && make topics
"""

import asyncio
import uuid

from confluent_kafka import Consumer, TopicPartition

from agent.prompts_client import PromptClient
from agent.worker import run_forever
from app.config import PROJECT_ROOT, get_settings
from tests.integration.test_outbox_relay import relay_all
from tests.integration.test_worker import (
    Script,
    article,
    cleanup,  # noqa: F401  (autouse: deletes test data)
    new_article,
)
from tests.unit.test_agent_graph import FakeLLM, FakeRetriever


def committed_offsets(group: str, topic: str) -> list[int]:
    c = Consumer({"bootstrap.servers": get_settings().kafka_bootstrap, "group.id": group})
    parts = c.list_topics(topic, timeout=10).topics[topic].partitions
    offsets = [tp.offset for tp in c.committed([TopicPartition(topic, p) for p in parts],
                                               timeout=10)]
    c.close()
    return offsets


async def test_kafka_message_becomes_a_draft_and_offset_is_committed():
    article_id = await new_article()
    await relay_all()                                   # outbox -> Redpanda
    group = f"test-worker-{uuid.uuid4().hex[:6]}"       # new group: reads from the beginning
    stop = asyncio.Event()
    task = asyncio.create_task(run_forever(
        stop, group_id=group, llm=FakeLLM(responder=Script()),
        prompts=PromptClient(PROJECT_ROOT / "prompts"), retriever_factory=FakeRetriever))
    try:
        for _ in range(120):                            # max 60 s
            if (await article(article_id)).status == "DRAFT_READY":
                break
            await asyncio.sleep(0.5)
    finally:
        stop.set()
        await asyncio.wait_for(task, 30)

    assert (await article(article_id)).status == "DRAFT_READY"
    assert max(committed_offsets(group, "press-release.received")) > 0
