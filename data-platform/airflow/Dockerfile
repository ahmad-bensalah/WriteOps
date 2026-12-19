# Airflow for the data platform: runs the same `make` targets that cron/ runs.
#
# Tasks call `make <target>`, so the image needs make, the Docker CLI (Spark jobs are
# `docker run` containers started on the host daemon) and uv (ingest, GX and contracts run
# in the platform's locked Python environment). That environment lives in /opt/platform-venv, built
# from uv.lock, so it never touches the host's .venv or Airflow's own packages.
FROM docker:29-cli AS docker-cli
FROM ghcr.io/astral-sh/uv:0.11.18 AS uv

FROM apache/airflow:3.4.1-python3.11

USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends make \
    && rm -rf /var/lib/apt/lists/*
COPY --from=docker-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=uv /uv /usr/local/bin/uv

ENV UV_PROJECT_ENVIRONMENT=/opt/platform-venv \
    UV_PYTHON=/usr/local/bin/python3.11 \
    UV_PYTHON_DOWNLOADS=never \
    UV_CACHE_DIR=/tmp/uv-cache \
    UV_NO_SYNC=1

COPY pyproject.toml uv.lock /opt/platform-lock/
RUN cd /opt/platform-lock \
    && uv sync --frozen --no-install-project \
    && rm -rf /tmp/uv-cache \
    && chmod -R a+rX /opt/platform-venv

USER airflow
