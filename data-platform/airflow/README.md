# Airflow

Airflow 3.4 schedules the data platform's batch work. Each task runs one `make` target, the
same target `cron/` runs, so the job logic and its failure checks stay in the Makefile.
Airflow adds run history, retries, a UI, and one rule cron could not enforce: only one Spark
container runs at a time.

## DAGs

| DAG | Schedule | Tasks | Replaces |
|---|---|---|---|
| `news_ingest` | every 5 min | `ingest` | `cron/ingest.sh` |
| `lakehouse_batch` | every 10 min (`:07`, `:17`, …) | `silver` → `silver_feedback` → `gold` → `gold_metrics` | `cron/batch.sh` |
| `iceberg_maintenance` | daily 03:17 | `maintain` | `cron/iceberg-maintenance.sh` |
| `data_quality` | daily 04:47 | `gx` → `contracts` | `make test-integration` by hand |

```mermaid
flowchart LR
    subgraph lakehouse_batch
        s[silver] --> sf[silver_feedback] --> g[gold] --> gm[gold_metrics]
    end
    subgraph data_quality
        gx[gx] --> c[contracts]
    end
    ingest[news_ingest] -->|Redpanda → Flink → bronze| s
    pool[(spark pool<br/>1 slot)] -.-> s & sf & g & gm & gx
    pool -.-> m[iceberg_maintenance]
```

Every DAG has `max_active_runs=1` and `catchup=False`: a slow run makes the next tick wait,
and Airflow never replays missed ticks. The Flink bronze job is a long-running stream, not a
batch task, so it stays outside Airflow (`make bronze`).

## Run it

```bash
make up          # the base stack: Redpanda, Postgres, MinIO, Iceberg REST, Flink
make airflow     # builds the image, creates the `airflow` database, starts Airflow
make airflow-check
```

Open http://localhost:8085. The UI listens on localhost only and has no login
(`SIMPLE_AUTH_MANAGER_ALL_ADMINS`), so do not expose that port. Stop it with
`make airflow-down`.

Do not run `cron/batch.cron` while Airflow is up: both would run the same jobs.

## How it works

- **Same paths as the host.** The checkout is mounted at its host path
  (`DATA_PLATFORM_REPO`). Spark tasks call `docker run -v $(CURDIR)/...` on the host's Docker
  daemon, so the paths `make` sees inside the container must exist on the host too.
- **Docker socket.** The container talks to the host daemon through
  `/var/run/docker.sock` and joins its group (`DOCKER_GID`). It runs as your user
  (`AIRFLOW_UID`), so the logs and extracts it writes stay yours.
- **Its own Python environment.** Ingest, GX and contracts run with `uv` in `/opt/platform-venv`,
  built from `uv.lock` at image build time. Airflow's packages and your host `.venv` are not
  touched.
- **Service names.** Inside the Compose network, tasks reach `redpanda:9092`,
  `http://redpanda:8081` and `http://iceberg-rest:8181`. These are passed on the `make`
  command line, so they win over `localhost` values from `.env`.
- **Metadata.** Airflow stores its state in the `airflow` database on the stack's Postgres,
  with the LocalExecutor and a parallelism of 2. The container is capped at 2 GB of memory.

## Files

```text
airflow/Dockerfile                      Airflow 3.4.1 + make + Docker CLI + uv
airflow/dags/dag_common.py              make_task() helper, stack addresses, Spark pool
airflow/dags/news_ingest.py
airflow/dags/lakehouse_batch.py
airflow/dags/iceberg_maintenance.py
airflow/dags/data_quality.py
deploy/compose/docker-compose.airflow.yml
deploy/compose/initdb/02-airflow.sql   creates the `airflow` database on a fresh volume
tests/unit/test_airflow_dags.py         static checks: targets exist, pools, cron parity
```
