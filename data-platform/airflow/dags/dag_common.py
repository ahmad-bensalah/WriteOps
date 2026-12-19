"""Shared helpers for the data platform DAGs.

Every task runs one `make` target from the checkout, the same target that cron/ runs. The
Makefile keeps its own failure checks (row counts, Traceback scans), so Airflow adds
scheduling, retries, history and one-Spark-at-a-time, not new job logic.
"""

from __future__ import annotations

import os
import shlex
from datetime import UTC, datetime, timedelta

from airflow.providers.standard.operators.bash import BashOperator

REPO = os.environ.get("DATA_PLATFORM_REPO", "/opt/data-platform")

# Inside the Compose network the services are reached by name, not through localhost.
# Command-line variables override the values `make` reads from .env.
STACK_VARS = {
    "KAFKA_BOOTSTRAP_SERVERS": "redpanda:9092",
    "SCHEMA_REGISTRY_URL": "http://redpanda:8081",
    "ICEBERG_REST_URI": "http://iceberg-rest:8181",
    "FLINK_REST_URL": "http://flink-jobmanager:8081",
}

# Spark jobs share one pool slot: the VM has room for one Spark container at a time.
SPARK_POOL = "spark"

START = datetime(2026, 12, 1, tzinfo=UTC)

DEFAULT_ARGS = {
    "owner": "data-platform",
    "retries": 1,
    "retry_delay": timedelta(minutes=2),
}


def make_command(target: str, **extra: str) -> str:
    """The shell command for one make target, with stack addresses and extra variables."""
    variables = {**STACK_VARS, **extra}
    assignments = " ".join(f"{k}={shlex.quote(v)}" for k, v in variables.items())
    return f"make -C {shlex.quote(REPO)} {target} {assignments}"


def make_task(
    target: str,
    *,
    spark: bool = False,
    timeout: timedelta = timedelta(minutes=20),
    **extra: str,
) -> BashOperator:
    """A task that runs `make <target>`. Spark targets take the single `spark` pool slot."""
    return BashOperator(
        task_id=target.replace("-", "_"),
        bash_command=make_command(target, **extra),
        cwd=REPO,
        pool=SPARK_POOL if spark else "default_pool",
        execution_timeout=timeout,
    )
