# Operations

## Scheduled work

`cron/batch.cron` is the reference schedule (install with `crontab -e`, then replace the
checkout path):

| Cadence | Job | Command |
|---|---|---|
| every 5 min | ingest | `cron/ingest.sh` → `make ingest` |
| every 10 min | batch | `cron/batch.sh` → `make silver silver-feedback gold gold-metrics` |
| daily 03:17 | Iceberg maintenance | `cron/iceberg-maintenance.sh` → `make maintain` |

Each wrapper takes a non-blocking `flock`, so an overrunning job skips the next tick instead
of stacking. Logs go to `cron/*.log` (gitignored). The ingest schedule is what keeps the
freshness metric under the 35-minute alert threshold.

Flink is not a cron job: `bronze-writer` is submitted once and runs continuously. `make bronze`
first cancels any running `bronze-writer` job, so re-running it does not leave two consumers in
the same group.

## Monitoring

    make monitoring       # Prometheus :9090, Grafana :3000, exporter :9108
    make metrics          # exporter alone, foreground
    make monitoring-down

The dashboard `WriteOps ingestion` has five panels: ingest freshness (yellow at 30 min, red at
35 min), DLQ depth, gold row counts by table, consumer lag by group, and checkpoint duration.
The exporter scrapes Kafka, the Flink REST API, and the Iceberg REST catalog; a failing source
omits its metric rather than stopping the endpoint.

## Iceberg maintenance

    make maintain
    ICEBERG_RETENTION_DAYS=14 make maintain

This runs `rewrite_data_files` and `expire_snapshots` on every bronze, silver, and gold table.
It is safe to run while queries are active. Expiry is what eventually removes old snapshots,
so any snapshot that must stay reproducible needs a retention window longer than the demo
cadence.

## Backup

    make backup
    BACKUP_DIR=/var/backups/writeops make backup

The script writes:

- `catalog.dump` — `pg_dump -Fc` of the `iceberg_catalog` Postgres database (the catalog
  pointer table: namespaces, table metadata locations, snapshots).
- `warehouse/` — a mirror of `s3://warehouse` (Parquet data, Iceberg metadata JSON, Flink
  checkpoints).
- `SHA256SUMS` — checksums for every backed-up file.

`backups/` is gitignored. A backup is only valid together with the warehouse mirror: the
catalog stores locations, not table data.

## Restore

    make restore
    BACKUP_DIR=/var/backups/writeops make restore

The script stops Flink and the catalog, terminates catalog connections, drops and recreates
`iceberg_catalog`, restores the dump, mirrors the warehouse back into MinIO, restarts the
services, and waits for `/v1/config`. After a restore, resubmit the streaming job with
`make bronze`; Flink checkpoints are part of the warehouse mirror, so the job restores from the
latest completed checkpoint.

Verified drill:

1. Create a probe table with three rows and read it back.
2. Back up (catalog 8 KiB, warehouse 8.3 MiB at the time of the drill).
3. Delete the table with `purgeRequested=true`; the table returns 404 and its S3 prefix is empty.
4. Restore, then read the probe again: the three rows are present.
5. Re-submit the bronze job and confirm it reaches RUNNING.

## Late events

`make late-event` publishes one feedback row dated before the split cutoff for an article that
already has a post-cutoff correction. The article then spans the cutoff and must be excluded
from both splits:

    make late-event
    make silver-feedback
    make gold

Expected: `excluded_articles=1`, and `max(train.created_at) < min(eval.created_at)` still holds.
`spark/jobs/late_event_check.sql` prints the late row and both boundary timestamps.

## Failure handling

- **TaskManager loss** — Flink restarts from the latest MinIO checkpoint. Events published
  during the outage are consumed after recovery; bronze may gain duplicate rows, while silver
  and gold stay deduplicated by `event_id`/`feedback_id`.
- **Serialization failure** — the event is published to `dlq` with the error, the producer
  exits non-zero, and `make dlq` reports the count without consuming it.
- **Feed outage** — ingest retries with backoff; a missed poll is recovered by the rolling time
  window, and the deterministic `event_id` prevents duplicates.
- **Catalog loss** — restore from `catalog.dump` plus the warehouse mirror; see above.
