"""FastAPI entrypoint for the Compliance Copilot backend."""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import history, query

app = FastAPI(title="Compliance Copilot API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(query.router)
app.include_router(history.router)


@app.get("/health")
def health() -> dict:
    """Basic liveness check, also used by docker-compose's healthcheck."""
    return {"status": "ok"}
