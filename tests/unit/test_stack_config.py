"""Static invariants for the local Compose stack and its init targets."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "deploy" / "compose" / "docker-compose.yml"
MAKEFILE = ROOT / "Makefile"


def compose() -> dict:
    return yaml.safe_load(COMPOSE.read_text())


def test_stack_services_are_declared():
    services = compose()["services"]
    assert {"redpanda", "minio", "postgres", "iceberg-rest"} <= set(services)


def test_catalog_is_backed_by_postgres_and_minio():
    env = compose()["services"]["iceberg-rest"]["environment"]
    assert env["CATALOG_URI"] == "jdbc:postgresql://postgres:5432/iceberg_catalog"
    assert env["CATALOG_S3_ENDPOINT"] == "http://minio:9000"
    assert env["CATALOG_S3_PATH__STYLE__ACCESS"] == "true"


def test_init_targets_cover_buckets_and_topics():
    makefile = MAKEFILE.read_text()
    assert "mc mb --ignore-existing local/warehouse local/landing" in makefile
    assert "dlq:1" in makefile
    assert "init: catalog-db buckets topics" in makefile
