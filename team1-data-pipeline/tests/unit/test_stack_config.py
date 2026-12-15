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


def test_bronze_job_lands_both_event_families_in_one_statement_set():
    sql = (ROOT / "flink" / "jobs" / "bronze_writer" / "bronze_writer.sql").read_text()
    assert "iceberg.bronze.news_articles_raw" in sql
    assert "iceberg.bronze.press_releases_raw" in sql
    assert "'topic' = 'news.article.ingested'" in sql
    assert "'topic' = 'press-release.received'" in sql
    assert "BEGIN STATEMENT SET;" in sql
    # FLINK SQL reserves LANGUAGE, so it must be quoted inside the typed payload.
    assert "`language` STRING" in sql


def test_bronze_job_lands_feedback_and_the_makefile_exposes_the_gold_loop():
    sql = (ROOT / "flink" / "jobs" / "bronze_writer" / "bronze_writer.sql").read_text()
    assert "iceberg.bronze.feedback_raw" in sql
    assert "'topic' = 'feedback.received'" in sql
    assert "flink-bronze-feedback" in sql
    assert "iceberg.bronze.quality_metrics_raw" in sql
    assert "'topic' = 'quality.metric.calculated'" in sql
    assert "flink-bronze-quality-metrics" in sql

    makefile = MAKEFILE.read_text()
    assert "quality.metric.calculated:3" in makefile
    for target in (
        "seed:",
        "silver-feedback:",
        "gold:",
        "gold-metrics:",
        "maintain:",
        "gold-loop: seed silver-feedback gold gold-metrics",
    ):
        assert target in makefile
    assert "GOLD_CUTOFF ?=" in makefile
    assert "JUDGE_MODEL ?=" in makefile
    assert "ICEBERG_RETENTION_DAYS ?=" in makefile


def test_monitoring_stack_is_optional_and_provisioned():
    compose = yaml.safe_load((ROOT / "deploy" / "compose" / "docker-compose.yml").read_text())
    services = compose["services"]
    for name in ("prometheus", "grafana"):
        assert name in services
        assert "monitoring" in services[name]["profiles"]
    assert services["prometheus"]["image"].startswith("prom/prometheus:")
    assert services["grafana"]["image"].startswith("grafana/grafana:")
    grafana_mounts = " ".join(services["grafana"]["volumes"])
    assert "provisioning" in grafana_mounts
    assert "dashboards" in grafana_mounts

    dashboard = ROOT / "deploy" / "monitoring" / "grafana" / "dashboards" / "writeops.json"
    panels = yaml.safe_load(dashboard.read_text())["panels"]
    assert len(panels) >= 5
    titles = {panel["title"] for panel in panels}
    assert "Ingest freshness" in titles
    assert "DLQ messages" in titles


def test_makefile_exposes_metrics_and_monitoring_targets():
    makefile = MAKEFILE.read_text()
    for target in ("metrics:", "monitoring:", "monitoring-down:"):
        assert target in makefile
    assert "--profile monitoring" in makefile
    assert "observability.exporter" in makefile
    assert "deploy/jars/.metrics.log" in makefile
    assert "cron/ingest.sh" in (ROOT / "cron" / "batch.cron").read_text()
    assert "cron/batch.sh" in (ROOT / "cron" / "batch.cron").read_text()
    assert "test-integration: gx contracts" in MAKEFILE.read_text()


def test_demo_backup_and_restore_targets_are_wired():
    makefile = MAKEFILE.read_text()
    for target in ("demo:", "demo-fallback:", "demo-report:", "late-event:", "backup:", "restore:"):
        assert target in makefile
    demo_block = makefile.split("demo: up", 1)[1].split("\n\n", 1)[0]
    for stage in (
        "ingest",
        "bronze",
        "silver",
        "seed",
        "silver-feedback",
        "gold",
        "gold-metrics",
        "gx",
        "demo-report",
    ):
        assert stage in demo_block
    assert "bronze-cancel" in makefile
    assert "ingest.late_event" in makefile
    for script in ("scripts/backup.sh", "scripts/restore.sh"):
        assert (ROOT / script).is_file()
        assert (ROOT / script).stat().st_mode & 0o111

    for doc in ("docs/architecture.md", "docs/demo.md", "docs/operations.md"):
        assert (ROOT / doc).is_file()
