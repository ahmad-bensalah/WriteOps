-- Bronze writer: one streaming job, ingestion topics -> Iceberg bronze.
--
-- Submitted by `make bronze` with execution.target=remote against the resident Flink
-- cluster. At-least-once: the job appends every event, including duplicates from a replay;
-- silver deduplicates by event_id/doc_id.
SET 'execution.runtime-mode' = 'streaming';
SET 'pipeline.name' = 'bronze-writer';
SET 'parallelism.default' = '1';
-- Iceberg commits on checkpoint boundaries. Checkpoints are durable in MinIO
-- (s3://warehouse/flink-checkpoints, RocksDB incremental) so a TaskManager restart can
-- restore without replaying the whole topic.
SET 'execution.checkpointing.interval' = '10s';
SET 'execution.checkpointing.storage' = 'filesystem';
SET 'execution.checkpointing.dir' = 's3://warehouse/flink-checkpoints';

CREATE CATALOG iceberg WITH (
  'type' = 'iceberg',
  'catalog-type' = 'rest',
  'uri' = 'http://iceberg-rest:8181',
  'warehouse' = 's3://warehouse/',
  'io-impl' = 'org.apache.iceberg.aws.s3.S3FileIO',
  's3.endpoint' = 'http://minio:9000',
  's3.path-style-access' = 'true'
);

CREATE DATABASE IF NOT EXISTS iceberg.bronze;

CREATE TABLE IF NOT EXISTS iceberg.bronze.news_articles_raw (
  event_id STRING,
  event_type STRING,
  event_time BIGINT,
  ingested_at BIGINT,
  source STRING,
  schema_version INT,
  payload STRING
) WITH (
  'format-version' = '2'
);

CREATE TABLE IF NOT EXISTS iceberg.bronze.press_releases_raw (
  event_id STRING,
  event_type STRING,
  event_time BIGINT,
  ingested_at BIGINT,
  source STRING,
  schema_version INT,
  payload ROW<
    doc_id STRING,
    url STRING,
    title STRING,
    body STRING,
    published_at STRING,
    `language` STRING,
    organization STRING,
    feed_id STRING,
    fetch_status STRING,
    fetch_error STRING
  >
) WITH (
  'format-version' = '2'
);

CREATE TABLE IF NOT EXISTS iceberg.bronze.feedback_raw (
  event_id STRING,
  event_type STRING,
  event_time BIGINT,
  ingested_at BIGINT,
  source STRING,
  schema_version INT,
  payload ROW<
    feedback_id STRING,
    article_id STRING,
    doc_id STRING,
    created_at BIGINT,
    correction_type STRING,
    original_text STRING,
    corrected_text STRING,
    `comment` STRING,
    reviewer_id STRING
  >
) WITH (
  'format-version' = '2'
);

CREATE TABLE IF NOT EXISTS iceberg.bronze.quality_metrics_raw (
  event_id STRING,
  event_type STRING,
  event_time BIGINT,
  ingested_at BIGINT,
  source STRING,
  schema_version INT,
  payload ROW<
    metric_id STRING,
    article_id STRING,
    doc_id STRING,
    calculated_at BIGINT,
    quality_score DOUBLE,
    model_version STRING,
    dimensions MAP<STRING, DOUBLE>
  >
) WITH (
  'format-version' = '2'
);

CREATE TEMPORARY TABLE kafka_news_articles (
  event_id STRING,
  event_type STRING,
  event_time BIGINT,
  ingested_at BIGINT,
  source STRING,
  schema_version INT,
  payload STRING
) WITH (
  'connector' = 'kafka',
  'topic' = 'news.article.ingested',
  'properties.bootstrap.servers' = 'redpanda:9092',
  'properties.group.id' = 'flink-bronze-news-articles',
  'properties.auto.offset.reset' = 'earliest',
  'scan.startup.mode' = 'earliest-offset',
  'value.format' = 'avro-confluent',
  'value.avro-confluent.url' = 'http://redpanda:8081'
);

CREATE TEMPORARY TABLE kafka_press_releases (
  event_id STRING,
  event_type STRING,
  event_time BIGINT,
  ingested_at BIGINT,
  source STRING,
  schema_version INT,
  payload ROW<
    doc_id STRING,
    url STRING,
    title STRING,
    body STRING,
    published_at STRING,
    `language` STRING,
    organization STRING,
    feed_id STRING,
    fetch_status STRING,
    fetch_error STRING
  >
) WITH (
  'connector' = 'kafka',
  'topic' = 'press-release.received',
  'properties.bootstrap.servers' = 'redpanda:9092',
  'properties.group.id' = 'flink-bronze-press-releases',
  'properties.auto.offset.reset' = 'earliest',
  'scan.startup.mode' = 'earliest-offset',
  'value.format' = 'avro-confluent',
  'value.avro-confluent.url' = 'http://redpanda:8081'
);

CREATE TEMPORARY TABLE kafka_feedback (
  event_id STRING,
  event_type STRING,
  event_time BIGINT,
  ingested_at BIGINT,
  source STRING,
  schema_version INT,
  payload ROW<
    feedback_id STRING,
    article_id STRING,
    doc_id STRING,
    created_at BIGINT,
    correction_type STRING,
    original_text STRING,
    corrected_text STRING,
    `comment` STRING,
    reviewer_id STRING
  >
) WITH (
  'connector' = 'kafka',
  'topic' = 'feedback.received',
  'properties.bootstrap.servers' = 'redpanda:9092',
  'properties.group.id' = 'flink-bronze-feedback',
  'properties.auto.offset.reset' = 'earliest',
  'scan.startup.mode' = 'earliest-offset',
  'value.format' = 'avro-confluent',
  'value.avro-confluent.url' = 'http://redpanda:8081'
);

CREATE TEMPORARY TABLE kafka_quality_metrics (
  event_id STRING,
  event_type STRING,
  event_time BIGINT,
  ingested_at BIGINT,
  source STRING,
  schema_version INT,
  payload ROW<
    metric_id STRING,
    article_id STRING,
    doc_id STRING,
    calculated_at BIGINT,
    quality_score DOUBLE,
    model_version STRING,
    dimensions MAP<STRING, DOUBLE>
  >
) WITH (
  'connector' = 'kafka',
  'topic' = 'quality.metric.calculated',
  'properties.bootstrap.servers' = 'redpanda:9092',
  'properties.group.id' = 'flink-bronze-quality-metrics',
  'properties.auto.offset.reset' = 'earliest',
  'scan.startup.mode' = 'earliest-offset',
  'value.format' = 'avro-confluent',
  'value.avro-confluent.url' = 'http://redpanda:8081'
);

BEGIN STATEMENT SET;

INSERT INTO iceberg.bronze.news_articles_raw
SELECT event_id, event_type, event_time, ingested_at, source, schema_version, payload
FROM kafka_news_articles;

INSERT INTO iceberg.bronze.press_releases_raw
SELECT event_id, event_type, event_time, ingested_at, source, schema_version, payload
FROM kafka_press_releases;

INSERT INTO iceberg.bronze.feedback_raw
SELECT event_id, event_type, event_time, ingested_at, source, schema_version, payload
FROM kafka_feedback;

INSERT INTO iceberg.bronze.quality_metrics_raw
SELECT event_id, event_type, event_time, ingested_at, source, schema_version, payload
FROM kafka_quality_metrics;

END;
