SET 'execution.runtime-mode' = 'batch';

CREATE CATALOG iceberg WITH (
  'type' = 'iceberg',
  'catalog-type' = 'rest',
  'uri' = 'http://iceberg-rest:8181',
  'warehouse' = 's3://warehouse/',
  'io-impl' = 'org.apache.iceberg.aws.s3.S3FileIO',
  's3.endpoint' = '__S3_ENDPOINT__',
  's3.path-style-access' = 'true'
);

CREATE DATABASE IF NOT EXISTS iceberg.bronze;

CREATE TABLE IF NOT EXISTS iceberg.bronze.smoke_probe (
  event_id STRING,
  event_type STRING,
  ingested_at TIMESTAMP_LTZ(3),
  payload STRING
) WITH ('format-version' = '2');

DELETE FROM iceberg.bronze.smoke_probe WHERE event_id = 'smoke-event-1';

INSERT INTO iceberg.bronze.smoke_probe
VALUES (
  'smoke-event-1',
  'news.article',
  TO_TIMESTAMP_LTZ(1764892800000, 3),
  '{"source":"flink-smoke"}'
);

SELECT event_id, event_type, ingested_at, payload FROM iceberg.bronze.smoke_probe;
