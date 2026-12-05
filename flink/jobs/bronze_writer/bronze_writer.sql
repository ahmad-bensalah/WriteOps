-- Bronze writer: one streaming job, news.article.ingested -> Iceberg bronze.
--
-- Submitted by `make bronze` with execution.target=remote against the resident Flink
-- cluster. At-least-once: the job appends every event, including duplicates from a replay;
-- silver deduplicates by event_id/doc_id (Phase 1 exit criterion).
SET 'execution.runtime-mode' = 'streaming';
SET 'pipeline.name' = 'bronze-news-articles';
SET 'parallelism.default' = '1';
-- Iceberg commits on checkpoint boundaries. Phase 1 keeps state in the JobManager (no
-- durable checkpoint store yet); Phase 2 moves checkpoints to MinIO and tests restore.
SET 'execution.checkpointing.interval' = '10s';
SET 'execution.checkpointing.storage' = 'jobmanager';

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

INSERT INTO iceberg.bronze.news_articles_raw
SELECT event_id, event_type, event_time, ingested_at, source, schema_version, payload
FROM kafka_news_articles;
