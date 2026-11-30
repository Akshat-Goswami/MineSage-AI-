"""Dispatch document processing through Celery locally or an on-demand runner."""
import logging
from threading import Thread

from fastapi import BackgroundTasks
from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.documents import DocumentVersion, ProcessingJob
from app.tasks import process_document

logger = logging.getLogger(__name__)


def run_document_job_inline(job_id: str) -> None:
    """Run the existing Celery task body locally without opening a broker connection."""
    result = process_document.apply(args=[job_id], task_id=f"inline-{job_id}", throw=False)
    if result.failed():
        # The task persists a safe error code/message on the job row. Avoid logging
        # exception text, which may contain provider or storage implementation data.
        logger.warning("Inline document processing failed", extra={"job_id": job_id})


def dispatch_document_job(job_id: str, background_tasks: BackgroundTasks) -> None:
    settings = get_settings()
    if settings.task_dispatch_mode == "inline":
        background_tasks.add_task(run_document_job_inline, job_id)
    else:
        process_document.delay(job_id)


def prepare_inline_recovery() -> list[str]:
    """Return durable unfinished jobs and reset interrupted work for idempotent replay."""
    db = SessionLocal()
    try:
        jobs = db.scalars(
            select(ProcessingJob)
            .where(ProcessingJob.status.in_(("queued", "processing")))
            .order_by(ProcessingJob.created_at, ProcessingJob.id)
        ).all()
        job_ids = [str(job.id) for job in jobs]
        for job in jobs:
            if job.status == "processing":
                job.status = "queued"
                job.processing_task_id = None
                job.error_code = None
                job.error_message = None
                job.started_at = None
                version = db.get(DocumentVersion, job.document_version_id)
                if version:
                    version.processing_status = "queued"
                    version.error_code = None
        db.commit()
        return job_ids
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def start_inline_recovery(job_ids: list[str]) -> Thread | None:
    if not job_ids:
        return None

    def recover() -> None:
        for job_id in job_ids:
            run_document_job_inline(job_id)

    thread = Thread(target=recover, name="document-job-recovery", daemon=True)
    thread.start()
    return thread
