#!/usr/bin/env bash
# Back up the Iceberg catalog database and the MinIO warehouse.
#
# Usage: scripts/backup.sh [backup-dir]
# The directory is replaced on every run, checksummed, and meant to be copied off the VM.
set -euo pipefail

dir=${1:-backups/latest}
postgres_user=${POSTGRES_USER:-writeops}
minio_user=${MINIO_ROOT_USER:-admin}
minio_password=${MINIO_ROOT_PASSWORD:-password123}

rm -rf "$dir"
mkdir -p "$dir/warehouse"

echo "backup: dumping iceberg_catalog to $dir/catalog.dump"
docker exec team1-data-postgres-1 pg_dump -U "$postgres_user" -d iceberg_catalog -Fc \
    > "$dir/catalog.dump"

echo "backup: mirroring s3://warehouse to $dir/warehouse"
docker run --rm --network team1-data_default \
    -e MC_USER="$minio_user" -e MC_PASSWORD="$minio_password" \
    -v "$(pwd)/$dir/warehouse:/warehouse" \
    --entrypoint /bin/sh pgsty/minio:latest -c \
    'mc alias set local http://minio:9000 "$MC_USER" "$MC_PASSWORD" >/dev/null &&
     mc mirror --overwrite local/warehouse /warehouse'

echo "backup: writing checksums"
(cd "$dir" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)

echo "backup: catalog=$(du -h "$dir/catalog.dump" | cut -f1) warehouse=$(du -sh "$dir/warehouse" | cut -f1)"
echo "backup: $dir ready"
