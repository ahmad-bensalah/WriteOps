#!/usr/bin/env bash
# Poll the licensed feeds, extract full text, and publish to Redpanda.
# Non-blocking lock: if the previous poll is still running, skip this tick.
set -euo pipefail

cd "$(dirname "$0")/.."
exec flock -n /tmp/team1-data-ingest.lock make ingest
