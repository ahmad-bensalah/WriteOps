"""The agent worker: Kafka -> LangGraph -> database (Step 8, handbook §12.2, §23).

    make worker

It reads 3 topics (all events with source = "writeops-api", others are skipped):
    press-release.received          a journalist submitted (or retried)  -> run the graph
    article.regeneration-requested  the journalist wants a new draft     -> resume at write
    article.reviewed (approved)     the editor approved                  -> resume -> finalize

For each event it decides what to do (decide(), a pure function) by looking at 2 things:
    the article status in the database, and the graph's checkpoint in Postgres.
        no checkpoint            -> start the graph
        checkpoint mid-run       -> CONTINUE it (a worker died here: T2-AC2)
        paused at human_review   -> resume with the decision (approve / regenerate)
        already done             -> skip (the same message can arrive twice)

Kafka offset: committed only AFTER the graph paused or ended (handbook §23). If the worker is
killed mid-run, the offset is not committed, Kafka gives the message to the next worker, and
the checkpoint makes it continue where the dead one stopped, without redoing finished nodes.
Messages for one article always go to the same partition (key = article_id), so only one
worker works on an article at a time.

Live stream (Step 10): during a run the worker publishes node progress and every word of the
draft to Redis (agent/streaming.py); the API forwards them to the browser (SSE).
"""

import asyncio
import logging
import signal
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from confluent_kafka import Consumer, KafkaError
from confluent_kafka.schema_registry.avro import AvroDeserializer
from confluent_kafka.serialization import MessageField, SerializationContext
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, StateSnapshot

from agent import tracing
from agent.graph import build_graph, postgres_checkpointer, thread
from agent.llm import BudgetExceeded, LLMProvider, get_llm, new_tracker
from agent.prompts_client import PromptClient, get_prompt_client
from agent.state import AgentContext
from agent.streaming import StreamPublisher, new_redis
from agent.tools import Retriever
from app.config import get_settings
from app.db import SessionLocal
from app.kafka import _registry
from app.models import Article
from app.services import generation
from app.services.events import SOURCE

log = logging.getLogger("agent.worker")

TOPICS = ["press-release.received", "article.regeneration-requested", "article.reviewed"]
GROUP_ID = "writeops-agent-worker"


# --- 1. decide what to do (pure function: easy to test) ----------------------------------
@dataclass
class Decision:
    action: str          # start | continue | approve | regenerate | save_pause | skip
    reason: str = ""


def decide(event_type: str, payload: dict, article_status: str | None,
           current_execution_id: str | None, snapshot: StateSnapshot | None) -> Decision:
    execution_id = payload.get("execution_id")
    if article_status is None:
        return Decision("skip", "article not found")
    if execution_id != current_execution_id:
        return Decision("skip", "old execution (a newer run exists)")

    values = snapshot.values if snapshot else {}
    paused = bool(snapshot and snapshot.interrupts)
    mid_run = bool(snapshot and snapshot.next) and not paused
    pause_is_this_run = paused and values.get("execution_id") == execution_id

    if event_type == "article.reviewed":
        if payload.get("decision") != "approved":
            return Decision("skip", "changes requested: the journalist edits, no AI work")
        if paused and article_status in ("APPROVED", "PUBLISHED"):
            return Decision("approve")
        return Decision("skip", "graph not waiting for a review")

    # press-release.received and article.regeneration-requested
    if article_status not in ("QUEUED", "GENERATING"):
        return Decision("skip", f"already done (status {article_status})")
    if pause_is_this_run:
        # the graph paused but the worker died before saving the draft: save it, no LLM call
        return Decision("save_pause")
    if paused and event_type == "article.regeneration-requested":
        return Decision("regenerate")
    if mid_run:
        return Decision("continue", "a previous worker stopped here")
    if values:
        return Decision("skip", "graph already finished")
    if event_type == "press-release.received":
        return Decision("start")
    return Decision("skip", "nothing to regenerate yet")


def start_state(article: Article) -> dict:
    return {"article_id": article.article_id, "execution_id": article.current_execution_id,
            "title": article.title, "source_text": article.source_text,
            "language": article.language, "target_length_words": article.target_length_words}


# --- 2. run it -----------------------------------------------------------------------------
class AgentWorker:
    def __init__(self, graph: CompiledStateGraph, *, llm: LLMProvider | None = None,
                 prompts: PromptClient | None = None,
                 retriever_factory: Callable[[], Retriever | None] | None = None,
                 session_factory=SessionLocal, redis=None):
        self.graph = graph
        self.llm = llm or get_llm()
        self.prompts = prompts or get_prompt_client()
        self.retriever_factory = retriever_factory or default_retriever   # Step 9: Qdrant
        self.sessions = session_factory
        self.redis = redis or new_redis()   # Step 10: live stream (no connection until used)

    async def handle(self, event_type: str, envelope: dict) -> str:
        """Process one event. Returns what was done (for logs and tests)."""
        payload = envelope.get("payload") or {}
        article_id = payload.get("article_id")
        if envelope.get("source") != SOURCE or not article_id:
            return "skip: not from writeops-api"  # e.g. Team 1's press releases from feeds

        async with self.sessions() as db:
            article = await db.get(Article, article_id)
            status = article.status if article else None
            current = article.current_execution_id if article else None
        snapshot = await self.graph.aget_state(thread(article_id)) if article else None
        decision = decide(event_type, payload, status, current, snapshot)
        info = {"article_id": article_id, "execution_id": current, "event_type": event_type,
                "action": decision.action, "reason": decision.reason}
        log.info("event", extra=info)
        if decision.action == "skip":
            return f"skip: {decision.reason}"

        execution_id = current
        if decision.action == "save_pause":
            stream = StreamPublisher(self.redis, article_id)
            await self._save_pause(article_id, execution_id, snapshot.values, [], 0, stream)
            return "save_pause"

        if decision.action == "start":
            graph_input: Any = start_state(article)
        elif decision.action == "continue":
            graph_input = None  # None = "continue from the last checkpoint"
        elif decision.action == "regenerate":
            graph_input = Command(
                resume={"action": "regenerate", "instructions": payload.get("instructions")},
                update={"execution_id": execution_id})  # the rewrite is a new execution
        else:  # approve
            graph_input = Command(resume={"action": "approve"})

        if decision.action != "approve":
            async with self.sessions() as db:
                await generation.start_run(db, article_id, execution_id)
        # Step 12: one Langfuse trace per execution (trace id = execution_id, session = article_id)
        with tracing.run(execution_id, article_id, decision.action):
            return await self._run(article_id, execution_id, graph_input, decision.action)

    async def _run(self, article_id: str, execution_id: str, graph_input: Any, action: str) -> str:
        nodes: list[str] = []
        started = time.monotonic()

        def elapsed() -> int:
            return int((time.monotonic() - started) * 1000)

        async def on_finalize(state: dict) -> None:
            async with self.sessions() as db:
                await generation.execution_done(db, article_id, execution_id, state,
                                                nodes=[*nodes, "finalize"], latency_ms=elapsed())

        # Step 10: live stream for generation runs (approve only runs finalize: nothing to show)
        stream = None if action == "approve" else StreamPublisher(self.redis, article_id)
        ctx = AgentContext(llm=self.llm, prompts=self.prompts, retriever=self.retriever_factory(),
                           tracker=new_tracker(), on_finalize=on_finalize,
                           on_token=stream.token if stream else None)
        try:
            # 2 modes: "tasks" says when a node STARTS, "updates" when it is DONE (and saved)
            async for mode, chunk in self.graph.astream(graph_input, thread(article_id),
                                                        context=ctx,
                                                        stream_mode=["tasks", "updates"]):
                if mode == "tasks":
                    if stream and "input" in chunk:   # a task start has "input", an end "result"
                        await stream.node(chunk["name"], "started")
                    continue
                for node in chunk:
                    if node != "__interrupt__":
                        nodes.append(node)
                        log.info("node done", extra={"article_id": article_id,
                                                     "execution_id": execution_id, "node": node})
                        if stream:
                            await stream.node(node, "done")
        except Exception as e:  # a node failed after its retries -> FAILED (the user can retry)
            if action == "approve":
                raise  # only the database can fail here: let Kafka deliver the message again
            status = "budget_exceeded" if isinstance(e, BudgetExceeded) else "failed"
            log.exception("agent run failed", extra={"article_id": article_id, "status": status})
            snap = await self.graph.aget_state(thread(article_id))
            async with self.sessions() as db:
                await generation.run_failed(db, article_id, execution_id, snap.values,
                                            error=f"{type(e).__name__}: {e}", status=status,
                                            nodes=nodes, latency_ms=elapsed())
            if stream:   # after the database: a browser that reloads sees the same status
                await stream.error(f"{status}: {type(e).__name__}")
            return status

        snap = await self.graph.aget_state(thread(article_id))
        if snap.interrupts:
            await self._save_pause(article_id, execution_id, snap.values, nodes, elapsed(),
                                   stream)
            return "draft_ready"
        return "completed"

    async def _save_pause(self, article_id, execution_id, state, nodes, latency_ms,
                          stream: StreamPublisher | None = None) -> None:
        async with self.sessions() as db:
            await generation.draft_ready(db, article_id, execution_id, state, nodes=nodes,
                                         latency_ms=latency_ms)
        log.info("draft ready", extra={"article_id": article_id, "execution_id": execution_id})
        if stream:   # only now: the browser may load the saved draft right after `done`
            await stream.done("DRAFT_READY")


def default_retriever() -> Retriever | None:
    """The Qdrant retriever (Step 9), or None (RAG_ENABLED=false, or the models are missing:
    run `make models`). None = the agent writes without news, claims "unverified"."""
    if not get_settings().rag_enabled:
        return None
    try:
        from rag.retriever import get_retriever
        return get_retriever()
    except Exception:  # models not downloaded, broken install... -> never block the article
        log.exception("RAG retriever unavailable, writing without news search")
        return None


# --- 3. the Kafka loop ---------------------------------------------------------------------
def build_consumer(group_id: str = GROUP_ID) -> Consumer:
    return Consumer({
        "bootstrap.servers": get_settings().kafka_bootstrap,
        "group.id": group_id,
        "enable.auto.commit": False,        # we commit ourselves, after the graph paused/ended
        "auto.offset.reset": "earliest",
        "max.poll.interval.ms": 900_000,    # one run can take minutes (free LLM rate limits)
    })


async def run_forever(stop: asyncio.Event, *, group_id: str = GROUP_ID, **worker_args) -> None:
    """worker_args (llm=, prompts=, retriever_factory=) are for tests; production uses defaults."""
    settings = get_settings()
    deserialize = AvroDeserializer(_registry())
    consumer = build_consumer(group_id)
    consumer.subscribe(TOPICS)
    log.info("agent worker started", extra={"topics": TOPICS, "group": group_id})
    try:
        async with postgres_checkpointer(settings.database_url) as saver:
            worker = AgentWorker(build_graph(saver), **worker_args)
            await asyncio.to_thread(worker.retriever_factory)  # load the RAG models now, not
                                                               # during the first article
            while not stop.is_set():
                msg = await asyncio.to_thread(consumer.poll, 1.0)
                if msg is None:
                    continue
                if msg.error():
                    if msg.error().code() != KafkaError._PARTITION_EOF:
                        log.error("kafka error", extra={"error": str(msg.error())})
                    continue
                try:
                    envelope = deserialize(msg.value(),
                                           SerializationContext(msg.topic(), MessageField.VALUE))
                except Exception:  # a broken message must not block the topic
                    log.exception("cannot read message, skipped",
                                  extra={"topic": msg.topic(), "offset": msg.offset()})
                    consumer.commit(message=msg, asynchronous=False)
                    continue
                outcome = await worker.handle(msg.topic(), envelope)
                consumer.commit(message=msg, asynchronous=False)  # only now: paused or ended
                log.info("message done", extra={"topic": msg.topic(), "offset": msg.offset(),
                                                "outcome": outcome})
    finally:
        consumer.close()
        tracing.flush()  # send the last Langfuse traces before the process ends
        log.info("agent worker stopped")


def main() -> None:
    from app.logging_setup import setup_logging

    setup_logging(get_settings().log_level, "writeops-agent-worker")
    stop = asyncio.Event()

    async def runner() -> None:
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):  # Ctrl+C / docker stop: finish, then exit
            loop.add_signal_handler(sig, stop.set)
        await run_forever(stop)

    asyncio.run(runner())


if __name__ == "__main__":
    main()
