"""FastAPI entrypoint for the Compliance Copilot backend.

This is a scaffold (task 1 of the build). Real routers (query/history) get
wired in during task 6, once ingestion (task 3), retrieval (task 4), and
generation (task 5) exist.
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings

app = FastAPI(title="Compliance Copilot API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict:
    """Basic liveness check, also used by docker-compose's healthcheck."""
    return {"status": "ok"}
