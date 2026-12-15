DROP TABLE IF EXISTS iceberg.bronze.restore_probe;

CREATE TABLE iceberg.bronze.restore_probe (
    id BIGINT,
    note STRING
) USING iceberg;

INSERT INTO iceberg.bronze.restore_probe VALUES
    (1, 'alpha'),
    (2, 'beta'),
    (3, 'gamma');

SELECT count(*) AS rows, min(note) AS first_note FROM iceberg.bronze.restore_probe;
