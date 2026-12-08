"""Download the local RAG models once (Step 9): e5-large (dense), bge-reranker-v2-m3-int8, bm25.

Run: HF_HUB_DISABLE_XET=1 uv run python scripts/download_models.py
(Xet downloads stayed at 0 bytes on this network: plain HTTP works.) Resumes partial files.
"""
import time
from pathlib import Path

from fastembed import SparseTextEmbedding, TextEmbedding
from fastembed.rerank.cross_encoder import TextCrossEncoder

CACHE = str(Path(__file__).resolve().parents[1] / "models")  # team2-writeops-app/models/ (git-ignored)
for label, cls, name in [
    ("1/3 dense  ", TextEmbedding, "intfloat/multilingual-e5-large"),
    ("2/3 rerank ", TextCrossEncoder, "BAAI/bge-reranker-v2-m3-int8"),
    ("3/3 bm25   ", SparseTextEmbedding, "Qdrant/bm25"),
]:
    t = time.time()
    print(f"START {label} {name}", flush=True)
    cls(name, cache_dir=CACHE)
    print(f"DONE  {label} {name} in {round(time.time() - t)} s", flush=True)
print("ALL DONE", flush=True)
