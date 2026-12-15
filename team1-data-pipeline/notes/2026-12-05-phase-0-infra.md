# 2026-12-05 — Phase 0: Iceberg REST catalog, buckets, topics

Scope: stand up the catalog and the init data that Phase 0 smoke needs. No pipeline code yet.

## Task log

- [x] Make reads `.env`; `make buckets` creates `warehouse` and `landing` idempotently
- [x] `iceberg_catalog` database (init script for fresh volumes + idempotent make target)
- [x] Iceberg REST catalog service backed by Postgres metadata and the MinIO warehouse
- [x] Redpanda topics with the planned partition counts
- [x] Static config test for service, catalog wiring and init targets
- [x] Flink 1.20 → bronze smoke (batch INSERT + read-back)
- [x] Spark 3.5 bronze → silver smoke (overwrite + count/min read-back)

## make buckets loads .env

**What it is** — The Makefile includes `.env` (`-include .env`) and exports the five
credentials/database variables, so recipes see the same values Compose sees. The bucket
target runs `mc` inside the running MinIO container because the image ships `/usr/bin/mc`.

**Why we did it** — The previous target referenced `$$MINIO_ROOT_USER` inside the container,
where Make's environment was never exported; `mc` authenticated with empty credentials and
the target "succeeded" because failures were swallowed with `|| true`. Silent success is a
worse failure than a red target. The `|| true` and the container-side variable reads are
gone; `mc mb --ignore-existing` makes the target replay-safe without hiding real errors.

**What we implemented** — `Makefile`: `.env` include, `?=` defaults, export list, `buckets`
target. `make up` now waits for healthchecks and runs `make init` (`catalog-db buckets
topics`).

## iceberg_catalog database

**What it is** — A second Postgres database that holds the Iceberg JDBC catalog tables. The
Compose mount `deploy/compose/initdb/01-iceberg-catalog.sql` creates it when PGDATA is first
initialized; `make catalog-db` covers volumes that already exist.

**Why we did it** — The REST server's JDBC backend needs the database before the first
catalog request. Postgres init scripts only run on an empty data directory, and this VM's
volume predates the script, so a single mechanism would fail on one of the two paths.

**What we implemented** — `deploy/compose/initdb/01-iceberg-catalog.sql`,
`catalog-db` target using `psql -tAc` plus `grep -q 1` before `CREATE DATABASE`.

## Iceberg REST catalog

**What it is** — `tabulario/iceberg-rest:1.6.0` exposing the Iceberg REST API on 8181,
configured with `JdbcCatalog` against `postgres:5432/iceberg_catalog` and `S3FileIO`
against `http://minio:9000` with path-style access.

**Why we did it** — Flink and Spark must share one catalog and one warehouse. The Tabular
image is the smallest Postgres-backed REST server that keeps catalog state across restarts;
`apache/iceberg-rest-fixture` defaults to an in-memory SQLite backend, and Lakekeeper or
Polaris add a migration service and auth surface we do not need in Phase 0.

Environment-variable names encode catalog properties: a single `_` becomes `.` and `__`
becomes `-`. The startup log confirms the decoded properties, including
`s3.path-style-access=true`; misspelling this is silent until the first S3 write.

**What we implemented** — `iceberg-rest` service in `deploy/compose/docker-compose.yml`
(depends on healthy Postgres and MinIO, `-Xmx768m`, port 8181).

Evidence:

    $ make catalog-db
    CREATE DATABASE
    $ make buckets
    Bucket created successfully `local/warehouse`.
    Bucket created successfully `local/landing`.
    $ docker compose ... up -d --wait --wait-timeout 120
    up-exit=0
    $ curl -s http://localhost:8181/v1/config -w 'http=%{http_code}\n'
    {"defaults":{},"overrides":{}} http=200
    $ curl -s -X POST http://localhost:8181/v1/namespaces \
        -H 'Content-Type: application/json' -d '{"namespace":["bronze"]}'
    {"namespace":["bronze"],"properties":{"location":"s3://warehouse/bronze"}} http=200

Catalog startup log:

    Creating catalog with properties: {jdbc.password=writeops, s3.path-style-access=true,
    jdbc.user=writeops, s3.endpoint=http://minio:9000,
    io-impl=org.apache.iceberg.aws.s3.S3FileIO,
    catalog-impl=org.apache.iceberg.jdbc.JdbcCatalog, jdbc.schema-version=V1,
    warehouse=s3://warehouse/, uri=jdbc:postgresql://postgres:5432/iceberg_catalog}

## Redpanda topics

**What it is** — Five topics: four event topics at 3 partitions and one `dlq` at 1
partition, replication factor 1.

**Why we did it** — These are the boundaries fixed in the plan: article and press-release
ingress, feedback, review outcomes, and a single quarantine topic. `rpk topic create` is not
idempotent and this Redpanda build has no `--if-not-exists`, so the target lists existing
topics and creates only the missing ones. Tolerating the error with `|| true` would hide
broker/permission failures.

**What we implemented** — `topics` target parsing `rpk topic list --format text`.

    $ make topics
    topic news.article.ingested created
    topic press-release.received created
    topic feedback.received created
    topic article.reviewed created
    topic dlq created
    NAME                    PARTITIONS  REPLICAS
    article.reviewed        3           1
    dlq                     1           1
    feedback.received       3           1
    news.article.ingested   3           1
    press-release.received  3           1

## Version pins for the smoke

**What it is** — Iceberg 1.7.2 with Flink 1.20.5 and Spark 3.5.10; runtime jars are
downloaded from Maven Central and checked against a committed SHA256 manifest.

**Why we did it** — The plan's Iceberg 1.6.x pin cannot run on Flink 1.20: the
`iceberg-flink-runtime-1.20` artifact first appears at Iceberg 1.7.0 (Maven Central
directory listing). Iceberg 1.7.2 is the last 1.7 patch, still ships
`iceberg-spark-runtime-3.5_2.12`, and keeps the Flink 1.20 pin rather than downgrading
Flink to 1.18. The REST server is 1.6.0; protocol compatibility with 1.7 clients is
verified by the smoke, not assumed.

**What we implemented** — `make jars`: downloads
`iceberg-flink-runtime-1.20-1.7.2.jar`, `iceberg-aws-bundle-1.7.2.jar`,
`iceberg-spark-runtime-3.5_2.12-1.7.2.jar` into the gitignored `deploy/jars/`, then
`sha256sum -c SHA256SUMS`. `make smoke-flink` and `make smoke-spark` mount single jars into
the official images and pass credentials through the environment, never through committed
SQL.

The Flink image ships no Hadoop classes. `CREATE CATALOG` failed with
`java.lang.ClassNotFoundException: org.apache.hadoop.conf.Configuration` because the Iceberg
REST client pulls in `HadoopConfigurable`. Hadoop client 3.3.6 (`hadoop-client-api` and
`hadoop-client-runtime`, 19 MB + 29 MB, shaded) is added to the same download/checksum list
and mounted into `/opt/flink/lib`. Spark's image already bundles Hadoop, so only Flink needs
it.

    $ make jars
    iceberg-aws-bundle-1.7.2.jar: OK
    iceberg-flink-runtime-1.20-1.7.2.jar: OK
    iceberg-spark-runtime-3.5_2.12-1.7.2.jar: OK
    hadoop-client-api-3.3.6.jar: OK
    hadoop-client-runtime-3.3.6.jar: OK

## Flink → bronze smoke

**What it is** — `smoke/flink_smoke.sql` runs in one throwaway Flink 1.20.5 container: create
the REST catalog, create `bronze`, drop and recreate `bronze.smoke_probe`, insert one fixed
row, then read it back with `SELECT CONCAT('SMOKE_OK:', COUNT(*))`.

**Why we did it** — The plan's exit gate is a queryable bronze row produced by Flink, not a
catalog that merely answers HTTP. The first version used `DELETE WHERE event_id=...` for
replay safety; Iceberg's Flink sink implements no `SupportsRowLevelDelete`, so the smoke
uses `DROP TABLE IF EXISTS` + `CREATE` instead. That is idempotent for a probe table and
keeps the INSERT path (the part under test) unchanged.

Two operational traps, both fixed:

1. **The SQL client exits 0 on SQL errors.** A `CREATE CATALOG` failure printed `[ERROR]`
   and still returned success, so `make smoke` could go green with no row. The recipe now
   tees the transcript to `deploy/jars/.smoke-flink.log`, fails on `[ERROR]`, and requires
   `SMOKE_OK:1` in the output. The assertion string is not present in the INSERT text, so it
   cannot match accidentally.
2. **The image pins `blob.server.port: 6124`.** In embedded mode the client's own gateway
   binds it before the mini-cluster starts, producing `Unable to open BLOB Server in
   specified port range: 6124`. `sql-client.sh -Dblob.server.port=0` lets the OS choose.

Non-interactive mode also requires `sql-client.execution.result-mode=TABLEAU`, and
`table.dml-sync=true` makes the INSERT finish before the read-back (otherwise the SELECT
runs against the pre-commit snapshot and prints an empty set).

**What we implemented** — `smoke/flink_smoke.sql`, `smoke-flink` target (Hadoop and Iceberg
jars mounted, AWS credentials from the environment, log capture and assertions),
`-Dblob.server.port=0`.

## Spark → silver smoke

**What it is** — `smoke/spark_smoke.sql` runs in one throwaway Spark 3.5.10 container
against the same REST catalog: create `silver`, `INSERT OVERWRITE` the bronze probe row, then
`SELECT COUNT(*), MIN(event_id)`.

**Why we did it** — This is the second half of the Phase 0 gate: the same catalog and
warehouse must be readable and writable by the batch engine. `INSERT OVERWRITE` rather than
`INSERT INTO` keeps the step replay-safe without deletes. Spark exits non-zero on SQL
failure, but the recipe still tees the transcript and asserts the result line
`1<TAB>smoke-event-1` so a formatting or empty-result regression fails the target.

**What we implemented** — `smoke/spark_smoke.sql`, `smoke-spark` target (Iceberg + AWS jars
mounted, REST catalog and S3 endpoint via `--conf`, log capture and assertion).

## Replay and restart

**What it is** — `make smoke` run twice in a row, then `make down` + `make up` + `make smoke`.

**Why we did it** — A smoke that only works on a warm machine hides state coupling. The
Phase 0 exit criteria require one command up/down with state persisted, and the probe must
not accumulate duplicate rows across runs.

**What we implemented** — No code change: the drop/create and `INSERT OVERWRITE` already make
the probe replay-safe. Evidence:

    $ make smoke        # second consecutive run
    smoke-exit=0 ... | SMOKE_OK:1 | ... 1  smoke-event-1 ... smoke-spark: ok
    $ make down; make up
    down=0; up=0 (topics and buckets re-listed, no errors)
    $ make smoke
    smoke=0 ... | SMOKE_OK:1 | ... 1  smoke-event-1 ... smoke-spark: ok

The catalog metadata lives in Postgres and the data in MinIO, so `down` (without `-v`)
leaves both the table and the row visible to both engines after the stack returns.

## Verification

Full gate from the running stack:

    $ make smoke
    ...
    |  SMOKE_OK:1 |
    1 row in set (1.54 seconds)
    smoke-flink: ok
    ...
    1	smoke-event-1
    Time taken: 0.629 seconds, Fetched 1 row(s)
    smoke-spark: ok
    smoke-exit=0

`make verify`:

    $ make verify
    All checks passed!
    13 files already formatted
    5 passed in 0.03s
    verify-exit=0

The failure guard was proven, not assumed: a deliberately invalid column alias in the
read-back produced a parse error, `[ERROR]` was found in the transcript, and the target
returned exit 2 with `smoke-flink: SQL statements failed`. The same run would previously
have exited 0.

## Follow-ups

- The Flink smoke pins `execution.target=local` and a blob-port override; Phase 1 replaces
  this with the long-running Flink service, so the smoke must be re-pointed at it.
- `make seed`, `make run`, `make test-integration` are still absent from the §13 command
  contract; add them when the corresponding code exists rather than stubbing false success.
