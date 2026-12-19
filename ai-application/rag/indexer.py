"""The RAG indexer: Team 1's news -> chunks -> vectors -> Qdrant (handbook §14.2, "Indexing").

    make indexer            reads Kafka news.article.ingested continuously (consumer group
                            writeops-rag-indexer), also indexes data/guidelines/ at start

One news event, step by step:
    1. parse_news_event   Team 1's envelope; the payload is a JSON TEXT (their Phase 1 format)
                          -> doc_id, url, title, text (content, or summary if no full text), ...
                          skipped: no text, or language not in en/fr/ar
    2. chunk_text         paragraph-aware chunks of ~400 tokens, 60 overlap (rag/chunking.py)
    3. embed              dense (meaning) + bm25 (exact words). Each chunk is embedded WITH the
                          article title in front ("contextual header"): a chunk that says "the
                          scheme" is then still found by a search for "miners pension".
    4. upsert             point id = uuid5(doc_id:chunk_no) -> same event twice = overwrite,
                          no duplicate. Old extra chunks of the same doc are deleted (an
                          article that became shorter).
The Kafka offset is committed after the upsert: if the indexer dies, the event comes again
and is simply overwritten (idempotent consumer).
"""

import asyncio
import json
import logging
import signal
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from qdrant_client import AsyncQdrantClient, models

from app.config import PROJECT_ROOT, get_settings
from rag.chunking import chunk_text, clean_text
from rag.embeddings import Embedder, get_embedder
from rag.store import DENSE, SPARSE, chunk_id, client, ensure_collection, point_id

log = logging.getLogger("rag.indexer")
TOPIC = "news.article.ingested"
GROUP_ID = "writeops-rag-indexer"
GUIDELINES_DIR = PROJECT_ROOT / "data" / "guidelines"


@dataclass
class NewsDoc:
    doc_id: str
    url: str
    title: str
    text: str
    language: str
    published_at: str | None   # ISO-8601 UTC
    source: str
    extra: dict


def parse_news_event(envelope: dict, languages: set[str]) -> tuple[NewsDoc | None, str]:
    """-> (doc, "") or (None, reason it is skipped)."""
    payload = envelope.get("payload")
    if isinstance(payload, str):            # Team 1 Phase 1: payload is a JSON string
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return None, "payload is not valid JSON"
    if not isinstance(payload, dict) or not payload.get("doc_id"):
        return None, "no doc_id"
    text = clean_text(payload.get("content") or payload.get("summary") or "")
    if not text:
        return None, "no text (metadata-only event)"
    language = (payload.get("language") or "").lower()[:2]
    if language not in languages:
        return None, f"language {language or '?'} not indexed"
    published = payload.get("published_at")
    if not published and envelope.get("event_time"):
        published = datetime.fromtimestamp(envelope["event_time"] / 1000, UTC).isoformat()
    return NewsDoc(doc_id=payload["doc_id"], url=payload.get("url", ""),
                   title=clean_text(payload.get("title") or ""), text=text, language=language,
                   published_at=published, source=envelope.get("source", ""),
                   extra={"feed_id": payload.get("feed_id"), "section": payload.get("section"),
                          "event_id": envelope.get("event_id")}), ""


def build_points(doc: NewsDoc, embedder: Embedder, *, max_tokens: int,
                 overlap: int) -> list[models.PointStruct]:
    """CPU work (run it in a thread): chunks + vectors -> Qdrant points."""
    chunks = chunk_text(doc.text, embedder.count_tokens, max_tokens=max_tokens, overlap=overlap)
    with_title = [f"{doc.title}\n{c.text}" if doc.title else c.text for c in chunks]
    dense = embedder.dense_documents(with_title)
    sparse = embedder.sparse_documents(with_title)
    now = datetime.now(UTC).isoformat()
    return [models.PointStruct(
        id=point_id(doc.doc_id, c.chunk_no),
        vector={DENSE: d, SPARSE: models.SparseVector(indices=list(s.indices),
                                                      values=list(s.values))},
        payload={"doc_id": doc.doc_id, "chunk_id": chunk_id(doc.doc_id, c.chunk_no),
                 "chunk_no": c.chunk_no, "chunks_total": len(chunks), "tokens": c.tokens,
                 "url": doc.url, "title": doc.title, "text": c.text, "language": doc.language,
                 "published_at": doc.published_at, "source": doc.source, "indexed_at": now,
                 **doc.extra},
    ) for c, d, s in zip(chunks, dense, sparse, strict=True)]


async def index_doc(qdrant: AsyncQdrantClient, collection: str, doc: NewsDoc,
                    embedder: Embedder) -> int:
    s = get_settings()
    points = await asyncio.to_thread(build_points, doc, embedder, max_tokens=s.rag_chunk_tokens,
                                     overlap=s.rag_chunk_overlap)
    await qdrant.upsert(collection, points=points, wait=True)
    # the article may have had MORE chunks before: delete the extra old ones
    await qdrant.delete(collection, points_selector=models.FilterSelector(filter=models.Filter(
        must=[models.FieldCondition(key="doc_id", match=models.MatchValue(value=doc.doc_id)),
              models.FieldCondition(key="chunk_no", range=models.Range(gte=len(points)))])))
    return len(points)


# --- editorial guidelines (the newsroom style guide) ----------------------------------------
def guideline_docs(folder: Path = GUIDELINES_DIR) -> list[NewsDoc]:
    """One doc per file in data/guidelines/: '# Title' first line, then the rules."""
    docs = []
    for path in sorted(folder.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        title = text.splitlines()[0].lstrip("# ").strip() if text else path.stem
        docs.append(NewsDoc(doc_id=f"guideline:{path.stem}", url=f"guidelines/{path.name}",
                            title=title, text=text, language="en", published_at=None,
                            source="newsroom", extra={"topic": path.stem}))
    return docs


async def index_guidelines(qdrant: AsyncQdrantClient, embedder: Embedder) -> int:
    name = get_settings().rag_guidelines_collection
    await ensure_collection(qdrant, name, embedder.dense_size)
    total = 0
    for doc in guideline_docs():
        total += await index_doc(qdrant, name, doc, embedder)
    log.info("guidelines indexed", extra={"collection": name, "chunks": total})
    return total


async def handle_event(qdrant: AsyncQdrantClient, envelope: dict, embedder: Embedder) -> str:
    s = get_settings()
    doc, reason = parse_news_event(envelope, set(s.rag_languages.split(",")))
    if doc is None:
        return f"skip: {reason}"
    n = await index_doc(qdrant, s.rag_news_collection, doc, embedder)
    return f"indexed {n} chunks"


# --- the Kafka loop -------------------------------------------------------------------------
async def run_forever(stop: asyncio.Event, *, group_id: str = GROUP_ID) -> None:
    from confluent_kafka import Consumer, KafkaError
    from confluent_kafka.schema_registry.avro import AvroDeserializer
    from confluent_kafka.serialization import MessageField, SerializationContext

    from app.kafka import _registry

    s = get_settings()
    embedder = await asyncio.to_thread(get_embedder)   # loads the models (a few seconds)
    qdrant = client()
    await ensure_collection(qdrant, s.rag_news_collection, embedder.dense_size)
    await index_guidelines(qdrant, embedder)
    deserialize = AvroDeserializer(_registry())
    consumer = Consumer({"bootstrap.servers": s.kafka_bootstrap, "group.id": group_id,
                         "enable.auto.commit": False, "auto.offset.reset": "earliest",
                         "max.poll.interval.ms": 600_000})
    consumer.subscribe([TOPIC])
    log.info("rag indexer started", extra={"topic": TOPIC, "group": group_id})
    try:
        while not stop.is_set():
            msg = await asyncio.to_thread(consumer.poll, 1.0)
            if msg is None:
                continue
            if msg.error():
                if msg.error().code() != KafkaError._PARTITION_EOF:
                    log.error("kafka error", extra={"error": str(msg.error())})
                continue
            try:
                envelope = deserialize(msg.value(), SerializationContext(TOPIC, MessageField.VALUE))
                outcome = await handle_event(qdrant, envelope, embedder)
            except (ValueError, TypeError, KeyError) as e:  # a broken event: skip it, log it
                outcome = f"skip: bad event ({e})"
            consumer.commit(message=msg, asynchronous=False)  # after the upsert
            log.info("news event", extra={"offset": msg.offset(), "outcome": outcome})
    finally:
        consumer.close()
        await qdrant.close()
        log.info("rag indexer stopped")


def main() -> None:
    from app.logging_setup import setup_logging

    setup_logging(get_settings().log_level, "writeops-rag-indexer")
    stop = asyncio.Event()

    async def runner() -> None:
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, stop.set)
        await run_forever(stop)

    asyncio.run(runner())


if __name__ == "__main__":
    main()
