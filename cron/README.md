# Scheduled jobs

## Iceberg maintenance

`iceberg-maintenance.sh` runs `make maintain`: it compacts data files and expires snapshots
older than `ICEBERG_RETENTION_DAYS` (default 7) for every bronze, silver, and gold table. The
script takes a non-blocking lock, so a slow run never overlaps the next one.

Install it with the user that owns the checkout:

```cron
17 3 * * * /home/laborant/team1-data/cron/iceberg-maintenance.sh >> /home/laborant/team1-data/cron/maintenance.log 2>&1
```

Check the log after the first run:

```bash
tail -20 /home/laborant/team1-data/cron/maintenance.log
```

`cron/maintenance.log` and the lock file under `/tmp` are local runtime artifacts and are not
committed.
