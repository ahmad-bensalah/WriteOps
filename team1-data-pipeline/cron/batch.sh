#!/usr/bin/env bash
# Refresh the curated tables from bronze: silver news, silver feedback, gold datasets and marts.
# The streaming bronze job runs continuously; this only runs the batch layer.
set -euo pipefail

cd "$(dirname "$0")/.."
exec flock -n /tmp/team1-data-batch.lock make silver silver-feedback gold gold-metrics
