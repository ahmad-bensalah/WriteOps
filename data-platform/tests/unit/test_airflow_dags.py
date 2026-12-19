"""Static invariants for the Airflow DAGs. Airflow itself is not needed to run them.

The DAGs only call make targets, so the checks are: every target exists, Spark targets take
the single Spark pool slot, and the schedules keep the cron cadence they replace.
`make airflow-check` covers the import check inside the real Airflow container.
"""

import ast
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
DAGS = ROOT / "airflow" / "dags"
MAKEFILE = (ROOT / "Makefile").read_text()


def dag_files() -> list[Path]:
    return sorted(p for p in DAGS.glob("*.py") if p.name != "dag_common.py")


def make_task_calls(path: Path) -> list[tuple[str, bool]]:
    """(target, spark) for every make_task(...) call in one DAG file."""
    calls = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "make_task":
            target = node.args[0].value
            spark = any(k.arg == "spark" and k.value.value is True for k in node.keywords)
            calls.append((target, spark))
    return calls


def dag_schedule(path: Path) -> str:
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.keyword) and node.arg == "schedule":
            return node.value.value
    raise AssertionError(f"{path.name} has no schedule")


def recipe(target: str) -> str:
    match = re.search(rf"^{re.escape(target)}:.*?\n((?:\t.*\n|\n)*)", MAKEFILE, re.M)
    assert match, f"make target {target!r} not found"
    return match.group(1)


def test_four_dags_exist():
    names = {p.stem for p in dag_files()}
    assert names == {"news_ingest", "lakehouse_batch", "iceberg_maintenance", "data_quality"}


def test_every_task_is_a_real_make_target():
    for path in dag_files():
        calls = make_task_calls(path)
        assert calls, f"{path.name} runs no make target"
        for target, _ in calls:
            recipe(target)


def test_spark_targets_take_the_spark_pool():
    for path in dag_files():
        for target, spark in make_task_calls(path):
            body = recipe(target)
            runs_spark = "$(SPARK_IMAGE)" in body or target == "gx"
            assert spark == runs_spark, f"{path.name}: {target} spark={spark}"


def test_batch_dag_keeps_the_cron_order():
    calls = [t for t, _ in make_task_calls(DAGS / "lakehouse_batch.py")]
    batch_sh = (ROOT / "cron" / "batch.sh").read_text()
    cron_targets = batch_sh.split("make ", 1)[1].split()
    assert calls == cron_targets


def test_schedules_match_the_cron_jobs_they_replace():
    cron = {}
    for line in (ROOT / "cron" / "batch.cron").read_text().splitlines():
        if line and not line.startswith("#"):
            fields = line.split()
            cron[Path(fields[5]).name] = " ".join(fields[:5])
    assert dag_schedule(DAGS / "news_ingest.py") == cron["ingest.sh"]
    assert dag_schedule(DAGS / "lakehouse_batch.py") == cron["batch.sh"]
    assert dag_schedule(DAGS / "iceberg_maintenance.py") == cron["iceberg-maintenance.sh"]


def test_dags_do_not_overlap_or_backfill():
    for path in dag_files():
        source = path.read_text()
        assert "max_active_runs=1" in source, path.name
        assert "catchup=False" in source, path.name


def test_airflow_service_mounts_the_checkout_at_the_host_path():
    path = ROOT / "deploy" / "compose" / "docker-compose.airflow.yml"
    compose = yaml.safe_load(path.read_text())
    svc = compose["services"]["airflow"]
    assert svc["profiles"] == ["airflow"]
    repo_mount = next(v for v in svc["volumes"] if "DATA_PLATFORM_REPO" in v)
    host, container = repo_mount.rsplit(":", 1)
    assert host.startswith("${DATA_PLATFORM_REPO") and container == "${DATA_PLATFORM_REPO}"
    assert "/var/run/docker.sock:/var/run/docker.sock" in svc["volumes"]
    assert all(p.startswith("127.0.0.1:") for p in svc["ports"])
    assert "pools set spark 1" in " ".join(svc["command"])


def test_airflow_metadata_db_is_created():
    assert (
        "CREATE DATABASE airflow"
        in (ROOT / "deploy" / "compose" / "initdb" / "02-airflow.sql").read_text()
    )
    assert "datname = 'airflow'" in MAKEFILE
