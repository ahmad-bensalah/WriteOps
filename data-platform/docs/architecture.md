# Architecture

WriteOps Data Platform is the data plane behind the writing agent: it ingests news and press
releases, lands an immutable bronze layer in MinIO + Iceberg, and produces the silver and gold
tables used to review and improve model output.

## Topology

```mermaid
flowchart LR
    subgraph sources[Upstream sources]
        EC[EC Press Corner RSS]
        UK[gov.uk Atom]
        GD[GDELT DOC 2.0]
    end

    EC -->|press-release.received| RP[(Redpanda)]
    UK -->|news.article.ingested| RP
    GD -->|news.article.ingested| RP

    RP --> FL[Flink: bronze writer]
    FL -->|append, at-least-once| B[(MinIO + Iceberg<br/>bronze)]
    FL -. checkpoints .-> CK[(s3://warehouse/flink-checkpoints)]

    B --> SP[Spark: silver + gold batch]
    SP --> S[(silver.news_articles<br/>silver.feedback)]
    S --> G[(gold.correction_training_set<br/>gold.llm_eval_set<br/>gold.article_quality_daily<br/>gold.topic_trends_hourly)]

    RP -->|dlq| D[(dlq topic)]
    EXP[metrics exporter] --> PROM[Prometheus]
    PROM --> GRAF[Grafana]
```

All services run on one Docker Compose network. Only Redpanda, Postgres, MinIO and the Iceberg
REST catalog are resident stores; Flink is the single streaming job; Spark runs on demand.

## Data flow

1. **Ingest** polls RSS/Atom feeds, normalizes URLs, and assigns `doc_id = sha256(normalized_url)`.
   Event bodies are fetched only for an allowlist of institutional hosts, after robots.txt.
   Every event carries a deterministic `event_id`, so a re-poll or replay collapses downstream.
2. **Redpanda** holds one topic per event family. Messages are Avro with the Confluent wire
   format and a schema-registry subject per topic. Serialization failures go to the single
   `dlq` topic with the original event and the error.
3. **Flink** consumes the topics and appends them to bronze Iceberg tables. Bronze is
   append-only and at-least-once; Iceberg commits happen on checkpoint boundaries, so
   checkpoints are stored in MinIO rather than JobManager memory.
4. **Spark batch** reads bronze, parses typed payloads, and MERGEs into silver keyed by
   `event_id` or `feedback_id`. The gold writer joins silver feedback to article metadata,
   assigns an article-level time split, and MERGEs the result into the two datasets and the
   two marts.
5. **Quality gates** (Great Expectations) read a Spark-extracted Parquet sample and fail on a
   schema violation or a train/eval leak. Versioned YAML contracts validate the gold column
   types, nullability, and allowed split values.
6. **Observability** exposes ingest freshness, consumer lag, DLQ depth, checkpoint duration,
   and gold row counts to Prometheus; Grafana renders the dashboard.

## Storage layout

| Layer | Table | Key | Partitioning |
|---|---|---|---|
| bronze | `news_articles_raw` | append-only, `event_id` | none |
| bronze | `press_releases_raw` | append-only, `event_id` | none |
| bronze | `feedback_raw` | append-only, `event_id` | none |
| bronze | `quality_metrics_raw` | append-only, `event_id` | none |
| silver | `news_articles` | `event_id` (MERGE) | `days(event_time)` |
| silver | `feedback` | `feedback_id` (MERGE) | `days(created_at)` |
| gold | `correction_training_set` | `feedback_id` (MERGE) | none |
| gold | `llm_eval_set` | `feedback_id` (MERGE) | none |
| gold | `article_quality_daily` | `(event_date, article_id)` (MERGE) | `event_date` |
| gold | `topic_trends_hourly` | `(hour_bucket, topic)` (MERGE) | `days(hour_bucket)` |
| gold | `dataset_manifests` | `(dataset, snapshot_id)` (MERGE) | none |

`dataset_manifests` records the Iceberg snapshot produced by each gold run. Reproducing a
dataset means reading the table `VERSION AS OF` that snapshot id.

## Identity and replay rules

- `doc_id = sha256(normalized_url)`; URL normalization lowercases scheme/host, drops tracking
  parameters and fragments, and sorts query pairs.
- `event_id = sha256(event_type + ":" + identity)`; `feedback_id` and `metric_id` are
  deterministic for seeded and late-drill events.
- Bronze may contain the same event more than once. Silver and gold are the deduplicating
  boundary; consumers must key on `event_id`/`feedback_id`, never on row position.
- Time is UTC and event-time everywhere. Gold splits are article-level: an article whose
  feedback spans the cutoff is excluded from both splits rather than leaking across them.

## Related documents

- [Event contracts](event-contracts.md) — envelope, topics, and payload fields.
- [Demo runbook](demo.md) — how to run the pipeline end to end.
- [Operations](operations.md) — backup, restore, maintenance, and failure drills.
