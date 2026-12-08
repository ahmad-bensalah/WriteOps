"""Runtime configuration, read once from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Settings:
    bootstrap_servers: str
    schema_registry_url: str
    topic: str

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            bootstrap_servers=os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:19092"),
            schema_registry_url=os.getenv("SCHEMA_REGISTRY_URL", "http://localhost:8081"),
            topic=os.getenv("INGEST_TOPIC", "news.article.ingested"),
        )
