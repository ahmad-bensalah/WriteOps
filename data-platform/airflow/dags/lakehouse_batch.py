"""Refresh silver and gold from bronze. Replaces cron/batch.sh.

The Flink bronze job streams continuously; this DAG runs only the Spark batch layer, in the
same order as `make silver silver-feedback gold gold-metrics`. Every Spark task takes the
single `spark` pool slot, so it never overlaps maintenance or the quality extract.
"""

from __future__ import annotations

from datetime import timedelta

from airflow.sdk import DAG, chain
from dag_common import DEFAULT_ARGS, START, make_task

with DAG(
    dag_id="lakehouse_batch",
    description="bronze -> silver news + feedback -> gold datasets -> gold marts",
    schedule="7-59/10 * * * *",
    start_date=START,
    catchup=False,
    max_active_runs=1,
    dagrun_timeout=timedelta(minutes=60),
    default_args=DEFAULT_ARGS,
    tags=["data-platform", "spark", "iceberg"],
    doc_md=__doc__,
):
    chain(
        make_task("silver", spark=True),
        make_task("silver-feedback", spark=True),
        make_task("gold", spark=True),
        make_task("gold-metrics", spark=True),
    )
