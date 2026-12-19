"""Compact Iceberg data files and expire old snapshots. Replaces cron/iceberg-maintenance.sh.

Retention comes from ICEBERG_RETENTION_DAYS in .env (default 7 days).
"""

from __future__ import annotations

from datetime import timedelta

from airflow.sdk import DAG
from dag_common import DEFAULT_ARGS, START, make_task

with DAG(
    dag_id="iceberg_maintenance",
    description="Nightly Iceberg compaction and snapshot expiry",
    schedule="17 3 * * *",
    start_date=START,
    catchup=False,
    max_active_runs=1,
    dagrun_timeout=timedelta(hours=2),
    default_args=DEFAULT_ARGS,
    tags=["data-platform", "spark", "iceberg", "maintenance"],
    doc_md=__doc__,
):
    make_task("maintain", spark=True, timeout=timedelta(hours=1))
