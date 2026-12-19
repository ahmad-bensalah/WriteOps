# Phase 0 — Bootstrap evidence (2026-12-05)

## Checklist

- [x] Persist the iximiuz play
- [x] Install Docker Engine + compose
- [x] Add laborant to docker group
- [x] Scaffold repo + compose stack
- [x] Bring up Redpanda + MinIO + Postgres
- [x] Fix MinIO image (official repo 404)
- [x] Verify service health
- [ ] Add Iceberg REST catalog + iceberg_catalog DB
- [ ] Flink -> bronze smoke test
- [ ] Spark read/write silver smoke test
- [ ] GDELT DOC/RSS quota test

## What was done

### Persist the play

persist_play succeeded; play state survives expiry. Restarted the play; it is running.

### Install Docker

apt installed docker.io 29.1.3-0ubuntu4.1 and docker-compose-v2 2.40.3+ds1-0ubuntu1.
systemctl is-active docker -> active. docker run --rm hello-world pulled successfully.
laborant added to the docker group; docker ps works without sudo.

### Compose stack

deploy/compose/docker-compose.yml brings up:

- redpandadata/redpanda:v24.3.1 (1 broker, --smp 1 --memory 1G, ports 9092/8081/9644)
- postgres:16 (5432)
- minio (9000/9001)

### MinIO image workaround

- minio/minio:latest -> pull access denied; Docker Hub API returns 404 for the repo.
- quay.io/minio/minio:latest and two RELEASE tags -> no such manifest.
- Working community images: pgsty/minio:latest, coollabsio/minio:latest.
- Chosen: pgsty/minio:latest (drop-in MinIO fork; ships /usr/bin/mc).
- Compose image line changed to pgsty/minio:latest. Stack came up.

### Health checks

- minio: curl http://localhost:9000/minio/health/live -> 200
- redpanda: rpk cluster health -> healthy
- postgres: pg_isready -U writeops -> accepting connections
- docker ps -> team1-data-{redpanda,minio,postgres}-1 running

### OpenCode

opencode v2.4.2 at /home/laborant/.opencode/bin/opencode; ~/.bashrc line 162 adds it to PATH.
Config: default_agent orchestrator, Context7 MCP, oh-my-opencode-slim + dcp plugins.

## Notes

- A transient Cloudflare 403 hit the iximiuz MCP endpoint once; retrying worked. VM-local OpenCode avoids the MCP round-trip.
- No swap on the VM: an OOM is a hard kill. Keep Flink and Spark from running heavy at once.
