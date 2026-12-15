"""All settings in one place.

Values come from environment variables (or the .env file). Nothing secret is written in code.
Each service (api, agent-worker, rag-indexer) reads the same Settings class.
"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# team2-writeops-app/.env, found from any folder (api/, agent/, tests, ...)
PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    # --- general ---
    env: str = "dev"  # dev | staging | prod (used in Langfuse tags and logs)
    service_name: str = "writeops-api"
    log_level: str = "INFO"

    # --- PostgreSQL (database writeops_app, served by Team 1's / Team 4's Postgres) ---
    database_url: str = "postgresql+asyncpg://writeops:writeops@localhost:5432/writeops_app"

    # --- Kafka / Redpanda + Schema Registry (owned by Team 1) ---
    kafka_bootstrap: str = "localhost:19092"
    schema_registry_url: str = "http://localhost:8081"
    # outbox relay (Step 5): run it inside the API, or alone with `make relay`
    outbox_relay_in_api: bool = False
    outbox_interval_ms: int = 500
    outbox_batch_size: int = 100
    outbox_max_attempts: int = 10  # after this many broker errors -> <topic>.dlq

    # --- Qdrant (RAG) and Redis (token streaming) ---
    qdrant_url: str = "http://localhost:6333"
    qdrant_timeout_seconds: int = 5   # Qdrant down -> the agent continues "unverified" (T2-AC5)
    redis_url: str = "redis://localhost:6379/0"
    # --- live stream (Step 10): worker -> Redis -> API -> browser (SSE) ---
    stream_redis_timeout_seconds: float = 0.5   # Redis down -> stop streaming, never block the AI
    stream_ping_seconds: int = 15        # SSE comment every 15 s so proxies keep the line open

    # --- RAG (Step 9): local models, downloaded once with scripts/download_models.py ---
    rag_enabled: bool = True                      # False = the agent writes without news search
    rag_model_dir: str = "models"                 # team2-writeops-app/models/ (git-ignored)
    rag_dense_model: str = "intfloat/multilingual-e5-large"   # meaning, 1024 numbers, 512 tokens
    rag_sparse_model: str = "Qdrant/bm25"                     # exact words (names, numbers)
    rag_rerank_model: str = "BAAI/bge-reranker-v2-m3-int8"    # the judge: 30 -> 6
    rag_news_collection: str = "news_chunks"
    rag_guidelines_collection: str = "editorial_guidelines"   # name used by Team 3's handbook
    rag_languages: str = "en,fr,ar"               # other languages are not indexed
    rag_chunk_tokens: int = 400                   # max size of one chunk
    rag_chunk_overlap: int = 60                   # tokens repeated at the start of the next chunk
    rag_candidates: int = 30                      # hybrid search returns 30 ...
    rag_top_k: int = 6                            # ... the reranker keeps the best 6
    rag_max_age_days: int = 30                    # only news from the last 30 days
    rag_rerank_enabled: bool = True
    # judge score below this = off-topic, not given to the writer (bge score -3 ≈ 5 % relevant)
    rag_min_rerank_score: float = -3.0

    # --- LLM: LiteLLM in front of Groq, OpenRouter, NVIDIA NIM (free models only) ---
    llm_provider: str = "litellm"  # litellm | fake (fake = tests and offline demo)
    # comma-separated fallback chains: first model used, the next one if it fails
    llm_writer_models: str = "groq/openai/gpt-oss-120b"
    llm_fast_models: str = "groq/openai/gpt-oss-20b"
    groq_api_key: str = ""
    openrouter_api_key: str = ""
    nvidia_nim_api_key: str = ""
    llm_timeout_seconds: float = 60.0
    llm_max_retries: int = 4  # on timeout / 5xx, with backoff, per model
    llm_rate_limit_retries: int = 0  # on 429: 0 = go to the next provider at once (Step 10)
    max_cost_per_execution_usd: float = 0.50

    # --- Prompt registry (Team 3) ---
    prompt_backend: str = "file"  # file (YAML stand-in) | langfuse (Team 3 registry)
    prompt_dir: str = "prompts"
    prompt_cache_ttl_seconds: int = 60

    # --- Langfuse (Team 3) ---
    langfuse_host: str = "http://localhost:3000"
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""

    # --- Correction classifier (Team 4) ---
    classifier_url: str = "http://localhost:8080"
    classifier_timeout_seconds: float = 0.5

    # --- Auth ---
    jwt_secret: str = "change-me-in-env"
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    cors_origins: str = "http://localhost:3001"
    allow_signup: bool = True  # self sign-up from the web app (new accounts are journalists)

    # --- Observability (OpenTelemetry -> Datadog Agent or Team 4 collector) ---
    otel_exporter_otlp_endpoint: str = ""  # empty = tracing export off


@lru_cache
def get_settings() -> Settings:
    return Settings()
