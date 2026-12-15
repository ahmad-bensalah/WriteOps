-- Runs only when the Postgres data directory is initialized.
-- For an existing volume, `make catalog-db` creates it idempotently.
CREATE DATABASE iceberg_catalog;
