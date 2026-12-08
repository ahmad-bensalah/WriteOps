CREATE DATABASE IF NOT EXISTS iceberg.silver;

CREATE TABLE IF NOT EXISTS iceberg.silver.smoke_probe (
  event_id STRING,
  event_type STRING,
  ingested_at TIMESTAMP,
  payload STRING
) USING iceberg;

INSERT OVERWRITE iceberg.silver.smoke_probe
SELECT event_id, event_type, CAST(ingested_at AS TIMESTAMP), payload
FROM iceberg.bronze.smoke_probe
WHERE event_id = 'smoke-event-1';

SELECT count(*) AS rows_written, min(event_id) AS event_id FROM iceberg.silver.smoke_probe;
