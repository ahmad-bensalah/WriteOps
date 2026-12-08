"""writeops-api entry point.

Run:  uv run uvicorn app.main:app --reload --port 8000
Docs: http://localhost:8000/docs  (Swagger, generated from the code)
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import problems
from app.config import get_settings
from app.logging_setup import setup_logging
from app.routers import articles, auth, feedback, health, press_releases, retrieval, stream
from app.services import outbox_relay

settings = get_settings()
setup_logging(settings.log_level, settings.service_name)



@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Optional: run the outbox relay inside the API (OUTBOX_RELAY_IN_API=true).
    Default is a separate process (`make relay`), like in production."""
    if not settings.outbox_relay_in_api:
        yield
        return
    stop = asyncio.Event()
    task = asyncio.create_task(outbox_relay.run_forever(stop))
    yield
    stop.set()
    await task


app = FastAPI(
    lifespan=lifespan,
    title="WriteOps API",
    version="0.1.0",
    description="Team 2 - journalist workspace backend: press releases, AI drafts, review, feedback.",
)

# CORS: only the web app origin may call the API from a browser (handbook §25)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

problems.install(app)  # every error -> RFC 9457 JSON

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(press_releases.router)
app.include_router(articles.router)
app.include_router(feedback.router)
app.include_router(retrieval.router)
app.include_router(stream.router)
