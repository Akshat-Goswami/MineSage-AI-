from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select

from app.core.celery_app import celery_app
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.documents import Document, DocumentChunk, DocumentChunkElement, DocumentElement, DocumentVersion, Embedding, ExtractedPage, ProcessingJob, StoredFile
from app.models.entities import AuditLog
from app.services.document_processing import chunks, extract
from app.services.document_storage import read_file
from app.services.embedding import embed


@celery_app.task(name="documents.process", bind=True, max_retries=2, acks_late=True, reject_on_worker_lost=True)
def process_document(self, job_id: str):
    db = SessionLocal()
    job_uuid = UUID(job_id)
    extracted_committed = False
    try:
        job = db.scalar(select(ProcessingJob).where(ProcessingJob.id == job_uuid).with_for_update())
        if not job or job.status == "completed":
            return {"status": "completed" if job else "missing"}
        task_id = self.request.id
        resume_extraction = job.status == "processing" and job.processing_task_id == task_id
        if job.status == "processing" and not resume_extraction:
            return {"status": "processing"}
        if not resume_extraction:
            job.status = "processing"
            job.attempts += 1
            job.started_at = datetime.now(timezone.utc)
            job.processing_task_id = task_id
        version = db.get(DocumentVersion, job.document_version_id)
        version.processing_status = "processing"
        version.error_code = None
        stored = db.scalar(select(StoredFile).where(StoredFile.document_version_id == version.id))
        if not stored:
            raise RuntimeError("Document original is unavailable")
        document = db.get(Document, version.document_id)
        if not resume_extraction:
            content = read_file(stored.storage_key)
            import hashlib
            if hashlib.sha256(content).hexdigest() != version.sha256:
                raise RuntimeError("Document checksum verification failed")
            pages = extract(content, version.media_type)
            # The job-row lock serializes deliveries. This transaction writes the
            # source pages/elements/chunks atomically before provider calls.
            db.query(ExtractedPage).filter_by(document_version_id=version.id).delete(synchronize_session=False)
            db.query(DocumentChunk).filter_by(document_version_id=version.id).delete(synchronize_session=False)
            page_rows = []
            for page in pages:
                row = ExtractedPage(document_version_id=version.id, page_number=page.number, extraction_method=page.method, text=page.text, metadata_json=getattr(page, "metadata", {}))
                db.add(row)
                db.flush()
                for index, element in enumerate(page.elements):
                    elem = DocumentElement(page_id=row.id, element_index=index, kind=element.get("kind", "text"), text=element["text"], heading=element.get("heading"), heading_level=element.get("heading_level"), bbox=element.get("bbox"), table_data=element.get("table_data"))
                    db.add(elem)
                    db.flush()
                    element["id"] = elem.id
                page_rows.append((page.number, page.method, page.text, page.elements))
            pieces = chunks(page_rows, get_settings().chunk_size, get_settings().chunk_overlap)
            for index, piece in enumerate(pieces):
                piece.pop("_table_element", None)
                chunk = DocumentChunk(document_version_id=version.id, document_id=document.id, organization_id=document.organization_id, project_id=document.project_id, chunk_index=index, **piece)
                db.add(chunk)
                db.flush()
                for element_order, element_id in enumerate(dict.fromkeys(piece["source_element_ids"])):
                    db.add(DocumentChunkElement(document_chunk_id=chunk.id, document_element_id=UUID(element_id), element_order=element_order))
            version.extraction_method = ",".join(sorted({page.method for page in pages}))[:32]
            db.flush()
            db.commit()
            extracted_committed = True
        else:
            # Celery redelivered the same task after worker loss. Resume the durable
            # post-extraction stage without creating duplicate source rows.
            pages = []
            pieces = []
            extracted_committed = True

        current_chunks = db.scalars(select(DocumentChunk).where(DocumentChunk.document_version_id == version.id).order_by(DocumentChunk.chunk_index)).all()
        vectors = embed([chunk.text for chunk in current_chunks]) if current_chunks else []
        if len(vectors) != len(current_chunks):
            raise RuntimeError("Embedding provider returned an unexpected result count")
        for chunk, vector in zip(current_chunks, vectors):
            if len(vector) != get_settings().embedding_dimensions:
                raise RuntimeError("Embedding dimensions did not match configuration")
            db.add(Embedding(chunk_id=chunk.id, model_name=get_settings().embedding_model, dimensions=len(vector), vector=vector))
        stored_pages = db.scalars(select(ExtractedPage).where(ExtractedPage.document_version_id == version.id)).all()
        needs_ocr = any(page.metadata_json.get("requires_ocr") and (page.extraction_method == "pymupdf_no_text" or not page.text.strip() or page.metadata_json.get("ocr_confidence_mean") is None or page.metadata_json.get("ocr_confidence_mean", 100) < 50) for page in stored_pages)
        version.processing_status = "partially_processed" if needs_ocr else "completed"
        version.error_code = "ocr_uncertain" if needs_ocr else None
        job.status = "failed" if needs_ocr else "completed"
        job.completed_at = datetime.now(timezone.utc)
        job.error_code = "ocr_uncertain" if needs_ocr else None
        job.error_message = "Scanned pages need OCR or the available OCR confidence is too low." if needs_ocr else None
        job.processing_task_id = None
        db.add(AuditLog(organization_id=document.organization_id, actor_id=version.created_by, action="document.processing_partial" if needs_ocr else "document.processing_completed", resource_type="document", resource_id=str(document.id)))
        db.commit()
        return {"status": version.processing_status, "pages": len(stored_pages), "chunks": len(current_chunks)}
    except Exception as exc:
        db.rollback()
        job = db.scalar(select(ProcessingJob).where(ProcessingJob.id == job_uuid).with_for_update())
        if job:
            version = db.get(DocumentVersion, job.document_version_id)
            if self.request.retries < self.max_retries:
                job.status = "queued"
                job.error_code = "retrying"
                job.error_message = "A transient processing error occurred; retry scheduled."
                if version:
                    version.processing_status = "queued"
                db.commit()
                raise self.retry(exc=exc, countdown=2 ** self.request.retries)
            job.status = "failed"
            job.error_code = "embedding_failed" if extracted_committed else "processing_failed"
            job.error_message = "Embedding generation failed; extracted text remains searchable." if extracted_committed else "Processing failed; inspect worker logs using the job id."
            job.processing_task_id = None
            if version:
                version.processing_status = "partially_processed" if extracted_committed else "failed"
                version.error_code = job.error_code
                document = db.get(Document, version.document_id)
                if document:
                    db.add(AuditLog(organization_id=document.organization_id, actor_id=version.created_by, action="document.processing_partial" if extracted_committed else "document.processing_failed", resource_type="document", resource_id=str(document.id)))
            db.commit()
        raise
    finally:
        db.close()


@celery_app.task(name="documents.recover_queued")
def recover_queued_documents():
    """Republish jobs committed by the API if it stopped before enqueueing them."""
    db = SessionLocal()
    try:
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=30)
        jobs = db.scalars(select(ProcessingJob).where(ProcessingJob.status == "queued", ProcessingJob.created_at < cutoff).order_by(ProcessingJob.created_at).limit(100)).all()
        for job in jobs:
            process_document.apply_async(args=[str(job.id)], task_id=f"recovery-{job.id}-{job.attempts}")
        return {"published": len(jobs)}
    finally:
        db.close()
