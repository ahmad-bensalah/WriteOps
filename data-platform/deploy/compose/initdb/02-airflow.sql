-- Airflow metadata database. Runs only when the Postgres data directory is initialized.
-- For an existing volume, `make airflow-db` creates it idempotently.
CREATE DATABASE airflow;
