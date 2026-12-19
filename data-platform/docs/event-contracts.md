# Event contracts

Every event is an Avro record registered per topic as `<topic>-value`. The first six fields are
the canonical envelope (`schemas/avro/envelope.avsc`); event schemas repeat them verbatim so
each subject can be registered without Avro schema references. `scripts/check_schemas.py`
enforces both the repetition and BACKWARD compatibility.

## Envelope

| Field | Type | Meaning |
|---|---|---|
| `event_id` | string | Deterministic dedup key |
| `event_type` | string | Topic/event name |
| `event_time` | long | Business time, UTC epoch milliseconds |
| `ingested_at` | long | Producer time, UTC epoch milliseconds |
| `source` | string | System that emitted the event |
| `schema_version` | int | Contract version, currently 1 |

Times are plain longs, not Avro timestamp logical types: Flink 1.20's `avro-confluent` format
cannot derive `TIMESTAMP_LTZ` from a timestamp column. Consumers convert at the boundary.

## Events

| Topic | Schema | Producer | Dedup key |
|---|---|---|---|
| `news.article.ingested` | `news_article_ingested.avsc` | ingest poller | `sha256("news.article.ingested:" + doc_id)` |
| `press-release.received` | `press_release_received.avsc` | ingest poller (EC Press Corner) | `sha256("press-release.received:" + doc_id)` |
| `feedback.received` | `feedback_received.avsc` | AI Application review surface | `sha256("feedback.received:" + feedback_id)` |
| `article.reviewed` | `article_reviewed.avsc` | AI Application review surface | `sha256("article.reviewed:" + review_id)` |
| `quality.metric.calculated` | `quality_metric_calculated.avsc` | LLMOps evaluator | `sha256("quality.metric.calculated:" + metric_id)` |

`news.article.ingested` keeps its payload as a JSON string because it was the first contract and
is already flowing; every later event uses a typed payload record.

### news.article.ingested payload (JSON string)

`doc_id`, `url` (normalized), `title`, `summary`, `published_at` (ISO-8601 UTC or null),
`language`, `section`, `feed_id`, `content` (extracted text or null), `fetch_status`,
`fetch_error`.

### press-release.received payload

`doc_id`, `url`, `title`, `body` (nullable), `published_at` (nullable ISO-8601), `language`,
`organization` (nullable), `feed_id`, `fetch_status`, `fetch_error` (nullable).

### feedback.received payload

`feedback_id`, `article_id` (nullable AI Application id), `doc_id`, `created_at` (epoch ms),
`correction_type` (one of `factual_error`, `missing_info`, `style`, `grammar`, `structure`,
`tone`, `other`), `original_text` (nullable), `corrected_text`, `comment` (nullable),
`reviewer_id` (nullable).

`correction_type` is a string so producers can add a label without a schema change; consumers
map unknown values to `other`.

### article.reviewed payload

`review_id`, `article_id`, `doc_id` (nullable), `reviewed_at` (epoch ms), `reviewer_id`
(nullable), `decision` (`approved` or `rejected`), `notes` (nullable).

### quality.metric.calculated payload

`metric_id`, `article_id`, `doc_id` (nullable), `calculated_at` (epoch ms), `quality_score`
(0.0-1.0, never a percentage), `model_version`, `dimensions` (nullable map of double).

## Compatibility policy

Compatibility is BACKWARD: a new schema must read data written with the previous one. Adding a
nullable field with a default is allowed; adding a required field, changing a type, or renaming
a field is not.

    make schema-check                      # compares schemas/avro/*.avsc against HEAD
    SCHEMA_COMPAT_ALLOW_BREAK=1 make schema-check   # only for a reviewed breaking change

The pre-commit hook runs the same check, so a breaking schema change cannot be committed by
accident. When a break is genuinely required, publish it under a new subject or a new schema
version and update this document in the same change.
