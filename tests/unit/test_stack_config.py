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


def test_flink_smoke_has_hadoop_and_detects_sql_errors():
    makefile = MAKEFILE.read_text()
    assert "hadoop-client-api-" in makefile
    assert "hadoop-client-runtime-" in makefile
    assert "/opt/flink/lib/hadoop-client-api.jar" in makefile
    assert "-Dblob.server.port=0" in makefile
    assert "grep -q '\\[ERROR\\]'" in makefile
    assert "SMOKE_OK:1" in makefile


def test_smoke_sql_is_replay_safe_and_asserts_rows():
    flink_sql = (ROOT / "smoke" / "flink_smoke.sql").read_text()
    spark_sql = (ROOT / "smoke" / "spark_smoke.sql").read_text()
    assert "DROP TABLE IF EXISTS iceberg.bronze.smoke_probe" in flink_sql
    assert "SMOKE_OK:" in flink_sql
    assert "SET 'table.dml-sync' = 'true'" in flink_sql
    assert "INSERT OVERWRITE iceberg.silver.smoke_probe" in spark_sql
