"""Settings, read once from the environment (and llmops/.env when present)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WRITEOPS_ROOT = ROOT.parent


def _load_dotenv(path: Path) -> None:
    """Minimal .env reader: KEY=VALUE lines; the real environment wins."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def _list(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


@dataclass(frozen=True)
class Settings:
    database_url: str
    label_backend: str
    prompts_dir: Path
    jwt_secret: str
    auth_disabled: bool
    langfuse_host: str
    langfuse_public_key: str
    langfuse_secret_key: str
    events_backend: str
    kafka_bootstrap_servers: str
    schema_registry_url: str
    feedback_group_id: str
    llm_provider: str
    writer_models: list[str]
    judge_models: list[str]
    judge_temperature: float
    iceberg_rest_uri: str
    s3_endpoint: str
    classifier_url: str

    @classmethod
    def from_env(cls) -> Settings:
        _load_dotenv(ROOT / ".env")
        env = os.environ.get
        prompts = Path(env("PROMPTS_DIR", "../ai-application/prompts"))
        return cls(
            database_url=env("LLMOPS_DATABASE_URL", "sqlite:///./llmops.db"),
            label_backend=env("LABEL_BACKEND", "file"),
            prompts_dir=prompts if prompts.is_absolute() else (ROOT / prompts).resolve(),
            jwt_secret=env("JWT_SECRET", ""),
            auth_disabled=env("AUTH_DISABLED", "0") == "1",
            langfuse_host=env("LANGFUSE_HOST", "http://localhost:3000"),
            langfuse_public_key=env("LANGFUSE_PUBLIC_KEY", ""),
            langfuse_secret_key=env("LANGFUSE_SECRET_KEY", ""),
            events_backend=env("EVENTS_BACKEND", "log"),
            kafka_bootstrap_servers=env("KAFKA_BOOTSTRAP_SERVERS", "localhost:19092"),
            schema_registry_url=env("SCHEMA_REGISTRY_URL", "http://localhost:8081"),
            feedback_group_id=env("FEEDBACK_GROUP_ID", "llmops-feedback-analyzer"),
            llm_provider=env("LLM_PROVIDER", "fake"),
            writer_models=_list(env("LLM_WRITER_MODELS", "")),
            judge_models=_list(env("LLM_JUDGE_MODELS", "")),
            judge_temperature=float(env("JUDGE_TEMPERATURE", "0")),
            iceberg_rest_uri=env("ICEBERG_REST_URI", "http://localhost:8181"),
            s3_endpoint=env("S3_ENDPOINT", "http://localhost:9000"),
            classifier_url=env("CLASSIFIER_URL", ""),
        )


@cache
def get_settings() -> Settings:
    return Settings.from_env()
