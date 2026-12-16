"""FastAPI application entry point.

Run locally (Windows, from backend/):
    uvicorn app.main:app --reload --port 8000
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.verifications import router as verifications_router
from app.core.config import get_settings
from app.workers.runner import cleanup_old_jobs, recover_interrupted_jobs

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Jobs live in memory, so anything left queued or running by a previous process is marked failed.
    recover_interrupted_jobs()
    cleanup_old_jobs(settings.job_retention_days)
    yield


app = FastAPI(
    title=settings.app_name,
    version=__version__,
    description="Verifies typeset PDFs against their original DOCX. Source files are read-only.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(verifications_router)


@app.get("/api/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__, "env": settings.app_env}
