"""Health probes (handbook §18, Team 4 §14) - used by Docker and Kubernetes.

/healthz  = "the process is alive"  (liveness: if it fails, Kubernetes RESTARTS the pod).
            Checks nothing outside the process: a database outage must not restart every pod.
/readyz   = "I can serve requests"  (readiness: if it fails, Kubernetes stops SENDING traffic,
            without restarting). Checks the database, which every API request needs.
"""

import asyncio

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.db import engine

router = APIRouter(tags=["health"])


@router.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok"}


@router.get("/readyz")
async def readyz():
    try:
        async with asyncio.timeout(2):
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
    except Exception as e:  # noqa: BLE001  (any failure = not ready, with the reason)
        return JSONResponse({"status": "not ready", "database": type(e).__name__}, status_code=503)
    return {"status": "ready", "database": "ok"}
