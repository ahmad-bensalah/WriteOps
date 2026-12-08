"""The judge: a cross-encoder reranker (handbook §14.5).

The hybrid search is fast but approximate: it compares vectors made SEPARATELY for the question
and for each chunk (bi-encoder). The reranker READS the question and the chunk TOGETHER and gives
a precise score. It is slower (one model run per pair), so we only use it on the 30 candidates
of the hybrid search, and keep the best 6.

    scores = get_reranker().scores("pension for former miners", ["text 1", "text 2", ...])
    -> [6.5, -11.0, ...]   higher = more useful for the question

Model: BAAI/bge-reranker-v2-m3-int8 (multilingual en/fr/ar, int8 = compressed: 4x smaller,
almost the same quality), local in models/.
"""

from functools import cache
from typing import Protocol

from app.config import get_settings
from rag.embeddings import model_dir


class Reranker(Protocol):
    def scores(self, query: str, texts: list[str]) -> list[float]: ...


class LocalReranker:
    def __init__(self, model: str, cache_dir: str):
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        # no ONNX memory arena: same reason as in embeddings.py (RAM stays stable)
        self._model = TextCrossEncoder(model, cache_dir=cache_dir, enable_cpu_mem_arena=False)

    def scores(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        return [float(s) for s in self._model.rerank(query, texts)]


@cache
def get_reranker() -> LocalReranker:
    return LocalReranker(get_settings().rag_rerank_model, model_dir())
