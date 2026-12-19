SET 'execution.runtime-mode' = 'batch';
SET 'execution.target' = 'local';
SET 'sql-client.execution.result-mode' = 'TABLEAU';
SET 'table.dml-sync' = 'true';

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

DROP TABLE IF EXISTS iceberg.bronze.smoke_probe;

CREATE TABLE iceberg.bronze.smoke_probe (
  event_id STRING,
  event_type STRING,
  ingested_at TIMESTAMP_LTZ(3),
  payload STRING
) WITH ('format-version' = '2');

INSERT INTO iceberg.bronze.smoke_probe
VALUES (
  'smoke-event-1',
  'news.article',
  TO_TIMESTAMP_LTZ(1764892800000, 3),
  '{"source":"flink-smoke"}'
);

SELECT CONCAT('SMOKE_OK:', CAST(COUNT(*) AS STRING)) AS smoke_check
FROM iceberg.bronze.smoke_probe
WHERE event_id = 'smoke-event-1';
