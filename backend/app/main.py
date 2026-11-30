import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.auth import router as auth_router
from app.api.projects import router as projects_router
from app.api.documents import router as documents_router
from app.api.regulatory import router as regulatory_router
from app.api.assistant import router as assistant_router
from app.api.scrutiny import router as scrutiny_router
from app.core.config import get_settings
from app.db.session import engine

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("minesage")
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.task_dispatch_mode == "inline":
        from app.services.document_jobs import prepare_inline_recovery, start_inline_recovery
        pending_jobs = prepare_inline_recovery()
        start_inline_recovery(pending_jobs)
    yield


app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_origin], allow_credentials=True, allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"], allow_headers=["Authorization", "Content-Type"])


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception):
    logger.exception("Unhandled request failure", extra={"path": request.url.path})
    return JSONResponse(status_code=500, content={"detail": "An unexpected server error occurred"})


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    from sqlalchemy import text
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ready", "database": "ok"}


app.include_router(auth_router, prefix="/api/v1")
app.include_router(projects_router, prefix="/api/v1")
app.include_router(documents_router, prefix="/api/v1")
app.include_router(regulatory_router, prefix="/api/v1")
app.include_router(assistant_router, prefix="/api/v1")
app.include_router(scrutiny_router, prefix="/api/v1")
