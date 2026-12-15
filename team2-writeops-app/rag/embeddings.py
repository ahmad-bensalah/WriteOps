"""Text -> vectors, with LOCAL models (no API, no quota, works offline) - handbook §14.3.

Two kinds of vectors for every chunk and every query:
    dense  (intfloat/multilingual-e5-large): 1024 numbers that hold the MEANING.
           "power cable" and "electricity interconnector" get close vectors.
    sparse (Qdrant/bm25): the EXACT WORDS and how rare they are (names, numbers, acronyms).
           Qdrant adds the IDF part (rare word = more weight) itself.

Rules we must follow for these models:
    - e5 wants a prefix: "query: " for a question, "passage: " for a document. fastembed does
      NOT add it (checked 2026-12-07), so we do. Without it, search quality drops.
    - bm25 scores a document (word frequency) and a query (each word = 1) differently:
      embed() for documents, query_embed() for queries.
    - documents and queries must ALWAYS use the same model: a vector from another model means
      nothing. The collection checks the vector size (rag/store.py).

The models are loaded once per process (they are big), from team2-writeops-app/models/.
Computing vectors uses the CPU: callers run it in a thread (asyncio.to_thread).
"""

import os
from functools import cache
from pathlib import Path
from typing import Protocol

from app.config import PROJECT_ROOT, get_settings

os.environ.setdefault("HF_HUB_OFFLINE", "1")        # models are local: never call HuggingFace
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")    # (if a download is needed: plain HTTP)


class SparseVec(Protocol):
    indices: list[int]
    values: list[float]


class Embedder(Protocol):
    dense_size: int

    def dense_documents(self, texts: list[str]) -> list[list[float]]: ...
    def dense_query(self, text: str) -> list[float]: ...
    def sparse_documents(self, texts: list[str]) -> list[SparseVec]: ...
    def sparse_query(self, text: str) -> SparseVec: ...
    def count_tokens(self, text: str) -> int: ...


def model_dir() -> str:
    return str(PROJECT_ROOT / get_settings().rag_model_dir)


class LocalEmbedder:
    """fastembed models from models/. One instance per process: use get_embedder()."""

    def __init__(self, dense_model: str, sparse_model: str, cache_dir: str):
        from fastembed import SparseTextEmbedding, TextEmbedding
        from tokenizers import Tokenizer

        # enable_cpu_mem_arena=False: ONNX Runtime keeps a memory "arena" that grows with every
        # search and is never given back (measured: 2.7 GB of models -> 5.6 GB after 2 searches).
        # Off = the process stays near the size of its models (important for Kubernetes limits).
        self._dense = TextEmbedding(dense_model, cache_dir=cache_dir, enable_cpu_mem_arena=False)
        self._sparse = SparseTextEmbedding(sparse_model, cache_dir=cache_dir)
        self.dense_size = len(self.dense_query("size check"))
        # a separate copy of the model's tokenizer, WITHOUT the 512 cut, to count tokens
        files = sorted(Path(cache_dir).glob(
            f"models--*{dense_model.split('/')[-1]}*/snapshots/*/tokenizer.json"))
        self._tokenizer = Tokenizer.from_file(str(files[0])) if files else None
        if self._tokenizer:
            self._tokenizer.no_truncation()

    def dense_documents(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self._dense.embed([f"passage: {t}" for t in texts])]

    def dense_query(self, text: str) -> list[float]:
        return next(iter(self._dense.embed([f"query: {text}"]))).tolist()

    def sparse_documents(self, texts: list[str]) -> list[SparseVec]:
        return list(self._sparse.embed(texts))

    def sparse_query(self, text: str) -> SparseVec:
        return next(iter(self._sparse.query_embed([text])))

    def count_tokens(self, text: str) -> int:
        if self._tokenizer is None:
            from rag.chunking import word_counter
            return word_counter(text)
        return len(self._tokenizer.encode(text, add_special_tokens=False).ids)


@cache
def get_embedder() -> LocalEmbedder:
    s = get_settings()
    return LocalEmbedder(s.rag_dense_model, s.rag_sparse_model, model_dir())
