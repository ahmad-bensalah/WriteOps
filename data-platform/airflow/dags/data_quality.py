"""Daily data quality gate: Great Expectations suites and gold contracts.

`gx` extracts a Parquet sample with Spark, then runs the bronze-envelope and gold
split/leakage suites. `contracts` checks contracts/*.yml against the gold column tuples.
Before Airflow these ran only by hand (`make test-integration`); now a failure shows up as a
failed run every morning, after the nightly maintenance.
"""

from __future__ import annotations

from datetime import timedelta

from airflow.sdk import DAG
from dag_common import DEFAULT_ARGS, START, make_task

with DAG(
    dag_id="data_quality",
    description="Great Expectations suites + gold data contracts",
    schedule="47 4 * * *",
    start_date=START,
    catchup=False,
    max_active_runs=1,
    dagrun_timeout=timedelta(hours=1),
    default_args=DEFAULT_ARGS,
    tags=["data-platform", "quality", "great-expectations"],
    doc_md=__doc__,
):
    make_task("gx", spark=True) >> make_task("contracts")
