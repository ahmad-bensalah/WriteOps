#!/usr/bin/env bash
# Restore the Iceberg catalog database and warehouse from scripts/backup.sh output.
#
# Usage: scripts/restore.sh [backup-dir]
# This is an in-place restore: Flink is stopped, the catalog database is recreated, the dump is
# replayed, and warehouse files are mirrored back so metadata and data agree again.
set -euo pipefail

dir=${1:-backups/latest}
compose="docker compose -f deploy/compose/docker-compose.yml --env-file .env"
postgres_user=${POSTGRES_USER:-writeops}
minio_user=${MINIO_ROOT_USER:-admin}
minio_password=${MINIO_ROOT_PASSWORD:-password123}

[ -s "$dir/catalog.dump" ] || { echo "restore: $dir/catalog.dump missing" >&2; exit 1; }
[ -d "$dir/warehouse" ] || { echo "restore: $dir/warehouse missing" >&2; exit 1; }

echo "restore: stopping Flink and the catalog API"
$compose stop flink-jobmanager flink-taskmanager iceberg-rest >/dev/null

echo "restore: recreating iceberg_catalog from $dir/catalog.dump"
docker exec team1-data-postgres-1 psql -U "$postgres_user" -d postgres -v ON_ERROR_STOP=1 \
    -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = 'iceberg_catalog' AND pid <> pg_backend_pid();" \
    -c "DROP DATABASE IF EXISTS iceberg_catalog;" \
    -c "CREATE DATABASE iceberg_catalog OWNER $postgres_user;" >/dev/null
docker exec -i team1-data-postgres-1 pg_restore -U "$postgres_user" -d iceberg_catalog \
    --no-owner --exit-on-error < "$dir/catalog.dump"

echo "restore: mirroring $dir/warehouse back to MinIO"
docker run --rm --network team1-data_default \
    -e MC_USER="$minio_user" -e MC_PASSWORD="$minio_password" \
    -v "$(pwd)/$dir/warehouse:/warehouse:ro" \
    --entrypoint /bin/sh pgsty/minio:latest -c \
    'mc alias set local http://minio:9000 "$MC_USER" "$MC_PASSWORD" >/dev/null &&
     mc mirror --overwrite /warehouse local/warehouse'

echo "restore: starting Flink and the catalog API"
$compose start iceberg-rest flink-jobmanager flink-taskmanager >/dev/null

for _ in $(seq 1 30); do
    if curl -fsS http://localhost:8181/v1/config >/dev/null 2>&1; then
        echo "restore: catalog API ready"
        exit 0
    fi
    sleep 2
done
echo "restore: catalog API did not become ready" >&2
exit 1
