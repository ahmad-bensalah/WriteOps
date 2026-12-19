"""Qdrant: the two collections, their indexes, and how a chunk becomes a point (handbook §14.3).

One point = one chunk:
    id       uuid5(doc_id + ":" + chunk_no)  -> the same chunk always gets the same id, so
             indexing the same Kafka event twice OVERWRITES it instead of making a duplicate
    vectors  "dense" (1024 numbers, cosine) + "bm25" (sparse, Qdrant adds the IDF weight)
    payload  doc_id, chunk_id, chunk_no, url, title, text, language, published_at, source, ...

Payload indexes (language, published_at, doc_id) make the filters fast AND precise: Qdrant
applies them during the vector search, not after (otherwise a filter could leave 2 results
instead of 30).

Collections:
    news_chunks           Team 1's news (news.article.ingested)
    editorial_guidelines  the newsroom style guide (data/guidelines/*.md)
"""

import uuid

from qdrant_client import AsyncQdrantClient, models

from app.config import get_settings

DENSE = "dense"
SPARSE = "bm25"
NAMESPACE = uuid.UUID("6f0d2c9e-4b1a-4c55-9a51-0d1e2f3a4b5c")  # fixed: ids never change


def point_id(doc_id: str, chunk_no: int) -> str:
    return str(uuid.uuid5(NAMESPACE, f"{doc_id}:{chunk_no}"))


def chunk_id(doc_id: str, chunk_no: int) -> str:
    """Short, readable id the LLM cites as evidence, e.g. "f85540b05f12-3"."""
    return f"{doc_id[:12]}-{chunk_no}"


def client() -> AsyncQdrantClient:
    s = get_settings()
    return AsyncQdrantClient(url=s.qdrant_url, timeout=s.qdrant_timeout_seconds)


class WrongVectorSize(Exception):
    """The collection was made with another embedding model: its vectors mean nothing now."""


async def ensure_collection(qdrant: AsyncQdrantClient, name: str, dense_size: int) -> None:
    if await qdrant.collection_exists(name):
        info = await qdrant.get_collection(name)
        size = info.config.params.vectors[DENSE].size
        if size != dense_size:
            raise WrongVectorSize(f"collection {name} has {size}-d vectors, the model makes "
                                  f"{dense_size}-d: delete it and index again")
        return
    await qdrant.create_collection(
        name,
        vectors_config={DENSE: models.VectorParams(size=dense_size,
                                                   distance=models.Distance.COSINE)},
        sparse_vectors_config={SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF)},
    )
    for field, kind in (("language", models.PayloadSchemaType.KEYWORD),
                        ("doc_id", models.PayloadSchemaType.KEYWORD),
                        ("published_at", models.PayloadSchemaType.DATETIME)):
        await qdrant.create_payload_index(name, field, kind)
