# syntax=docker/dockerfile:1
#
# ONE image for every Python service of Team 2 (Step 15). Same code, a different command:
#
#   api      uvicorn app.main:app --host 0.0.0.0 --port 8000      (default command, port 8000)
#   migrate  alembic -c api/alembic.ini upgrade head               (run once before the others)
#   relay    python -m app.services.outbox_relay                   (outbox -> Kafka)
#   worker   python -m agent.worker                                (LangGraph agent)
#   indexer  python -m rag.indexer                                 (news -> Qdrant)
#
# Kubernetes-ready (handbook T4 §13.2): 2 stages (no build tools in the final image), non-root
# user 10001, all settings from environment variables (no .env inside), logs to stdout,
# SIGTERM = clean stop. The 3 RAG models are inside the image (2.7 GB): a pod starts without
# downloading anything (HF_HUB_OFFLINE=1). Memory: api/worker ~2.7 GB, peak ~4.1 GB (decision 15).
#
#   docker build -f deploy/Dockerfile -t writeops/team2-app:dev .     (from team2-writeops-app/)

# --- stage 1: install the Python packages -------------------------------------------------
FROM python:3.11-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.12.17 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
# dependency files first: this slow layer is rebuilt only when they change
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# --- stage 2: the image that runs ---------------------------------------------------------
FROM python:3.11-slim
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin app
WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
# big and rarely changed -> before the code, so a code change does not copy 2.7 GB again
COPY --chown=10001:10001 models/ ./models/
COPY --chown=10001:10001 prompts/ ./prompts/
COPY --chown=10001:10001 schemas/ ./schemas/
COPY --chown=10001:10001 data/ ./data/
COPY --chown=10001:10001 scripts/ ./scripts/
COPY --chown=10001:10001 api/ ./api/
COPY --chown=10001:10001 agent/ ./agent/
COPY --chown=10001:10001 rag/ ./rag/

ENV PATH=/app/.venv/bin:$PATH \
    PYTHONPATH=/app/api:/app \
    PYTHONUNBUFFERED=1 \
    HF_HUB_OFFLINE=1
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/healthz')" || exit 1
# --proxy-headers: behind Kubernetes ingress / Traefik, read the real client address
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
