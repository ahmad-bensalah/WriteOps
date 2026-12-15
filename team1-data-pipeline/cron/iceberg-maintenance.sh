#!/usr/bin/env bash
# Compact Iceberg data files and expire snapshots older than ICEBERG_RETENTION_DAYS.
# Safe to run at any time; a lock prevents overlapping runs.
set -euo pipefail

cd "$(dirname "$0")/.."
exec flock -n /tmp/team1-data-maintenance.lock make maintain
