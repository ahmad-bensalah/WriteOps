SELECT count(*) AS rows, min(note) AS first_note FROM iceberg.bronze.restore_probe;
