# Scheduled jobs (fallback)

Airflow is the default scheduler: see [../airflow/README.md](../airflow/README.md). Use this
cron schedule only on a host too small for Airflow, and never run both at once.

The host schedule lives in `batch.cron`; each script takes a non-blocking `flock`. A tick that
finds the previous run still going exits immediately instead of stacking work.

| Job | Script | Cadence | What it does |
|---|---|---|---|
| Ingest | `ingest.sh` | every 5 min | Polls EC Press Corner and gov.uk, extracts full text, publishes to Redpanda |
| Batch | `batch.sh` | every 10 min | `make silver silver-feedback gold gold-metrics` from bronze |
| Iceberg maintenance | `iceberg-maintenance.sh` | daily 03:17 | Compaction and snapshot expiry (`ICEBERG_RETENTION_DAYS`, default 7) |

Install as the user that owns the checkout, replacing the placeholder path:

```cron
*/5 * * * * /path/to/team1-data/cron/ingest.sh >> /path/to/team1-data/cron/ingest.log 2>&1
7-59/10 * * * * /path/to/team1-data/cron/batch.sh >> /path/to/team1-data/cron/batch.log 2>&1
17 3 * * * /path/to/team1-data/cron/iceberg-maintenance.sh >> /path/to/team1-data/cron/maintenance.log 2>&1
```

Or copy the three lines from `batch.cron`. Logs and lock files under `/tmp` are runtime
artifacts and are not committed.

Check the first runs:

```bash
tail -20 cron/ingest.log
tail -20 cron/batch.log
tail -20 cron/maintenance.log
```
