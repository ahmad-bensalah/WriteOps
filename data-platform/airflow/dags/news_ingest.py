"""Poll the licensed feeds and publish to Redpanda. Replaces cron/ingest.sh."""

from __future__ import annotations

from datetime import timedelta

from airflow.sdk import DAG
from dag_common import DEFAULT_ARGS, START, make_task

with DAG(
    dag_id="news_ingest",
    description="Poll EC Press Corner and gov.uk, extract full text, publish Avro events",
    schedule="*/5 * * * *",
    start_date=START,
    catchup=False,
    max_active_runs=1,
    dagrun_timeout=timedelta(minutes=15),
    # The next tick polls the same feeds, and identity is URL-derived, so a retry adds nothing.
    default_args={**DEFAULT_ARGS, "retries": 0},
    tags=["data-platform", "ingest", "kafka"],
    doc_md=__doc__,
):
    make_task("ingest", timeout=timedelta(minutes=10))
