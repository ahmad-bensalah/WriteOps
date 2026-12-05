# Notes index

Append-only evidence log. Never rewrite an old note; supersede and link back.

- 2026-12-05-phase-0-bootstrap.md — VM provisioning, Docker install, Compose stack, MinIO image workaround, health checks.
- 2026-12-05-git-bootstrap.md — repository init, .gitignore, ruff config, tracked pre-commit hook, hook failure/pass evidence.
- 2026-12-05-phase-0-infra.md — .env-aware make targets, MinIO buckets, iceberg_catalog DB, REST catalog, Redpanda topics, Iceberg 1.7.2 pins, Flink→bronze and Spark→silver smoke with error detection.
- 2026-12-05-datasource-candidates.md — candidate ingest sources: GDELT DOC/raw streams, licence-clean institutional feeds, rejected publisher APIs and wires, recommended Phase 1 plan.
- 2026-12-05-gdelt-quota-recon.md — DOC 2.0 returns 429 per source IP from the VM's shared NAT; raw 15-minute file index reachable in 0.16 s; poller backoff requirements.
- 2026-12-05-phase-1-skeleton.md — generic RSS/Atom adapter (EC Press Corner, gov.uk), Avro envelope and idempotent producer, resident Flink bronze job with checkpoints, Spark silver MERGE, replay drill (silver stable at 30), `make run`/`make demo-skeleton`; Grafana panel deferred.
- 2026-12-05-phase-2-hardening.md — GDELT DOC 2.0 adapter with backoff, licence-guarded full text (EC document API), typed Avro contracts with a BACKWARD gate, typed press-release landing, single DLQ, MinIO/RocksDB checkpoints, TaskManager kill/restore drill, clean-state gate.
- 2026-12-05-phase-3-gold-datasets.md — deterministic demo seed, silver feedback taxonomy, article-level time split with manifests, pinned eval judge and cost, quality/trend marts, idempotent MERGE, Iceberg maintenance cron, exit-gate proof.
- 2026-12-05-phase-4-quality-observability.md — two GX suites (bronze envelope, gold leakage with injected failure), versioned gold contracts in `make verify`, Prometheus exporter for freshness/lag/DLQ/checkpoints/gold rows, Grafana dashboard, host cron, `make test-integration`.
- 2026-12-05-phase-5-hardening-demo.md — scripted `make demo`, pinned-snapshot fallback, late-event exclusion drill, catalog+warehouse backup/restore drill, architecture/demo/operations docs, duplicate-job guard, acceptance-criteria review.
