from pathlib import Path
from uuid import UUID
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.auth import current_user
from app.core.authorization import is_platform_admin, project_access
from app.core.config import get_settings
from app.db.session import get_db
from app.models.documents import Document, DocumentChunk, DocumentElement, DocumentVersion, Embedding, ExtractedPage, ProcessingJob, StoredFile
from app.models.entities import AuditLog, Project, User
from app.services.document_storage import persist_upload, read_file, remove_file
from app.services.audit import record
from app.services.embedding import embed
from app.schemas.documents import ArchiveOut, DocumentListOut, DocumentOut, PagesOut, ProcessingStatusOut, UploadOut
from app.services.document_jobs import dispatch_document_job

router = APIRouter(tags=["documents"])


def scoped_project(db: Session, user: User, project_id: UUID) -> Project:
    return project_access(db, user, project_id)


def scoped_document(db: Session, user: User, document_id: UUID) -> Document:
    query = select(Document).where(Document.id == document_id)
    if not is_platform_admin(db, user):
        query = query.where(Document.organization_id == user.organization_id)
    document = db.scalar(query)
    if not document:
        raise HTTPException(404, "Document not found")
    scoped_project(db, user, document.project_id)
    return document


def can_edit_project(db: Session, user: User, project: Project) -> bool:
    from app.models.entities import ProjectMember
    member = db.get(ProjectMember, (project.id, user.id))
    return bool(is_platform_admin(db, user) or user.role == "admin" or user.role == "technical_reviewer" or project.owner_id == user.id or (member and member.role in {"editor", "reviewer"}))


def version_out(version: DocumentVersion):
    return {"id": version.id, "document_id": version.document_id, "version_number": version.version_number, "original_filename": version.original_filename, "media_type": version.media_type, "byte_size": version.byte_size, "sha256": version.sha256, "processing_status": version.processing_status, "extraction_method": version.extraction_method, "error_code": version.error_code, "created_at": version.created_at}


async def create_version(db: Session, user: User, document: Document, file: UploadFile):
    content = await file.read(get_settings().max_upload_bytes + 1)
    storage_key, digest, media_type = persist_upload(file.filename, content, file.content_type)
    try:
        # Serialize version numbering for concurrent uploads to one logical document.
        document = db.scalar(select(Document).where(Document.id == document.id, Document.organization_id == document.organization_id).with_for_update())
        if not document:
            raise HTTPException(404, "Document not found")
        next_number = (db.scalar(select(func.max(DocumentVersion.version_number)).where(DocumentVersion.document_id == document.id)) or 0) + 1
        filename = (file.filename or "document").replace("\\", "/").split("/")[-1]
        version = DocumentVersion(document_id=document.id, organization_id=document.organization_id, version_number=next_number, original_filename=filename[:255], media_type=media_type, byte_size=len(content), sha256=digest, processing_status="queued", created_by=user.id)
        db.add(version)
        db.flush()
        db.add(StoredFile(document_version_id=version.id, storage_key=storage_key))
        job = ProcessingJob(document_version_id=version.id, pipeline_version="v1", status="queued")
        db.add(job)
        db.flush()
        return version, job, storage_key
    except Exception:
        remove_file(storage_key)
        raise


@router.post("/projects/{project_id}/documents", status_code=202, response_model=UploadOut)
async def upload_document(project_id: UUID, background_tasks: BackgroundTasks, file: UploadFile = File(...), title: str = Form(..., min_length=1, max_length=300), category: str = Form("other", max_length=64), db: Session = Depends(get_db), user: User = Depends(current_user)):
    project = scoped_project(db, user, project_id)
    if not can_edit_project(db, user, project):
        raise HTTPException(403, "Only the project owner, reviewer, or administrator may upload documents")
    document = Document(organization_id=project.organization_id, project_id=project.id, owner_id=user.id, title=title, category=category)
    db.add(document)
    db.flush()
    version, job, storage_key = await create_version(db, user, document, file)
    record(db, user, "document.uploaded", "document", str(document.id), {"version": version.version_number, "sha256": version.sha256}, organization_id=document.organization_id)
    try:
        db.commit()
    except Exception:
        db.rollback()
        remove_file(storage_key)
        raise
    try:
        dispatch_document_job(str(job.id), background_tasks)
    except Exception:
        job.status = "failed"
        job.error_code = "queue_unavailable"
        version.processing_status = "failed"
        version.error_code = "queue_unavailable"
        db.add(AuditLog(organization_id=document.organization_id, actor_id=user.id, action="document.queue_failed", resource_type="document", resource_id=str(document.id)))
        db.commit()
    return {"document_id": document.id, "version": version_out(version), "job_id": job.id, "job_status": job.status}


@router.get("/projects/{project_id}/documents", response_model=list[DocumentListOut])
def list_documents(project_id: UUID, db: Session = Depends(get_db), user: User = Depends(current_user)):
    scoped_project(db, user, project_id)
    rows = db.execute(select(Document, DocumentVersion).join(DocumentVersion, DocumentVersion.document_id == Document.id).where(Document.project_id == project_id, Document.organization_id == scoped_project(db, user, project_id).organization_id, Document.status == "active").order_by(Document.created_at.desc(), DocumentVersion.version_number.desc())).all()
    result = []
    seen = set()
    for document, version in rows:
        if document.id not in seen:
            result.append({"id": document.id, "title": document.title, "category": document.category, "status": document.status, "created_at": document.created_at, "latest_version": version_out(version)})
            seen.add(document.id)
    return result


@router.get("/documents/{document_id}", response_model=DocumentOut)
def get_document(document_id: UUID, db: Session = Depends(get_db), user: User = Depends(current_user)):
    document = scoped_document(db, user, document_id)
    versions = db.scalars(select(DocumentVersion).where(DocumentVersion.document_id == document.id).order_by(DocumentVersion.version_number.desc())).all()
    return {"id": document.id, "project_id": document.project_id, "title": document.title, "category": document.category, "status": document.status, "versions": [version_out(v) for v in versions]}


@router.post("/documents/{document_id}/versions", status_code=202, response_model=UploadOut)
async def upload_version(document_id: UUID, background_tasks: BackgroundTasks, file: UploadFile = File(...), db: Session = Depends(get_db), user: User = Depends(current_user)):
    document = scoped_document(db, user, document_id)
    project = scoped_project(db, user, document.project_id)
    if not can_edit_project(db, user, project):
        raise HTTPException(403, "Only the project owner, reviewer, or administrator may upload document versions")
    version, job, storage_key = await create_version(db, user, document, file)
    record(db, user, "document.version_uploaded", "document", str(document.id), {"version": version.version_number, "sha256": version.sha256}, organization_id=document.organization_id)
    try:
        db.commit()
    except Exception:
        db.rollback()
        remove_file(storage_key)
        raise
    try:
        dispatch_document_job(str(job.id), background_tasks)
    except Exception:
        job.status = "failed"
        job.error_code = "queue_unavailable"
        version.processing_status = "failed"
        version.error_code = "queue_unavailable"
        db.commit()
    return {"document_id": document.id, "version": version_out(version), "job_id": job.id, "job_status": job.status}


@router.get("/documents/{document_id}/versions/{version_id}/pages", response_model=PagesOut)
def document_pages(document_id: UUID, version_id: UUID, db: Session = Depends(get_db), user: User = Depends(current_user)):
    document = scoped_document(db, user, document_id)
    version = db.scalar(select(DocumentVersion).where(DocumentVersion.id == version_id, DocumentVersion.document_id == document.id))
    if not version:
        raise HTTPException(404, "Document version not found")
    pages = db.scalars(select(ExtractedPage).where(ExtractedPage.document_version_id == version.id).order_by(ExtractedPage.page_number)).all()
    return {"version": version_out(version), "pages": [{"page_number": p.page_number, "extraction_method": p.extraction_method, "text": p.text} for p in pages]}


@router.get("/documents/{document_id}/versions/{version_id}/pages/{page_number}")
def document_page(document_id: UUID, version_id: UUID, page_number: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    document = scoped_document(db, user, document_id)
    version = db.scalar(select(DocumentVersion).where(DocumentVersion.id == version_id, DocumentVersion.document_id == document.id))
    if not version:
        raise HTTPException(404, "Document version not found")
    page = db.scalar(select(ExtractedPage).where(ExtractedPage.document_version_id == version.id, ExtractedPage.page_number == page_number))
    if not page:
        raise HTTPException(404, "Extracted page not found")
    return {"document_id": document.id, "version_id": version.id, "version_number": version.version_number,
            "document_name": version.original_filename, "page_number": page.page_number,
            "extraction_method": page.extraction_method, "text": page.text}


@router.get("/documents/{document_id}/versions/{version_id}/status", response_model=ProcessingStatusOut)
def document_processing_status(document_id: UUID, version_id: UUID, db: Session = Depends(get_db), user: User = Depends(current_user)):
    document = scoped_document(db, user, document_id)
    version = db.scalar(select(DocumentVersion).where(DocumentVersion.id == version_id, DocumentVersion.document_id == document.id))
    if not version:
        raise HTTPException(404, "Document version not found")
    job = db.scalar(select(ProcessingJob).where(ProcessingJob.document_version_id == version.id).order_by(ProcessingJob.created_at.desc()))
    return {"document_id": document.id, "version_id": version.id, "processing_status": version.processing_status, "job_status": job.status if job else None, "error_code": version.error_code, "updated_at": job.completed_at or job.started_at if job else version.created_at}


@router.get("/documents/{document_id}/versions/{version_id}/original")
def document_original(document_id: UUID, version_id: UUID, db: Session = Depends(get_db), user: User = Depends(current_user)):
    document = scoped_document(db, user, document_id)
    version = db.scalar(select(DocumentVersion).where(DocumentVersion.id == version_id, DocumentVersion.document_id == document.id))
    if not version:
        raise HTTPException(404, "Document version not found")
    stored = db.scalar(select(StoredFile).where(StoredFile.document_version_id == version.id))
    from fastapi.responses import Response
    safe_name = Path(version.original_filename).name
    record(db, user, "document.original_accessed", "document", str(document.id), {"version": version.version_number}, organization_id=document.organization_id)
    db.commit()
    return Response(read_file(stored.storage_key), media_type=version.media_type, headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(safe_name, safe='')}", "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


@router.post("/documents/{document_id}/versions/{version_id}/retry", status_code=202, response_model=UploadOut)
def retry_document_processing(document_id: UUID, version_id: UUID, background_tasks: BackgroundTasks, db: Session = Depends(get_db), user: User = Depends(current_user)):
    document = scoped_document(db, user, document_id)
    project = scoped_project(db, user, document.project_id)
    if not can_edit_project(db, user, project):
        raise HTTPException(403, "Only the project owner, reviewer, or administrator may retry processing")
    version = db.scalar(select(DocumentVersion).where(DocumentVersion.id == version_id, DocumentVersion.document_id == document.id))
    if not version:
        raise HTTPException(404, "Document version not found")
    if version.processing_status != "failed" and not (version.processing_status == "partially_processed" and version.error_code in {"embedding_failed", "ocr_uncertain"}):
        raise HTTPException(409, "This document version is not eligible for retry")
    job = db.scalar(select(ProcessingJob).where(ProcessingJob.document_version_id == version.id, ProcessingJob.pipeline_version == "v1"))
    if not job:
        raise HTTPException(409, "Processing job is unavailable")
    job.status = "queued"
    job.attempts = 0
    job.error_code = None
    job.error_message = None
    job.completed_at = None
    version.processing_status = "queued"
    version.error_code = None
    record(db, user, "document.processing_retried", "document", str(document.id), {"version": version.version_number}, organization_id=document.organization_id)
    db.commit()
    try:
        dispatch_document_job(str(job.id), background_tasks)
    except Exception:
        job.status = "failed"
        job.error_code = "queue_unavailable"
        version.processing_status = "failed"
        version.error_code = "queue_unavailable"
        db.commit()
        raise HTTPException(503, "Document processing queue is unavailable") from None
    return {"document_id": document.id, "version": version_out(version), "job_id": job.id, "job_status": job.status}


@router.get("/projects/{project_id}/documents/search")
def search_documents(project_id: UUID, q: str, limit: int = 10, document_id: UUID | None = None, version_id: UUID | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    project = scoped_project(db, user, project_id)
    if not q.strip() or len(q) > 500:
        raise HTTPException(422, "Search query must contain 1 to 500 characters")
    from app.services.retrieval import retrieve_project_chunks
    matches, mode = retrieve_project_chunks(db, project, q, limit=limit, document_id=document_id, version_id=version_id)
    settings = get_settings()
    return {"query": q, "provider": settings.embedding_provider, "retrieval_mode": mode, "results": [
        {"document_id": document.id, "document_title": document.title, "version_id": version.id,
         "version_number": version.version_number, "chunk_id": chunk.id, "text": chunk.text,
         "page_start": chunk.page_start, "page_end": chunk.page_end, "section_path": chunk.section_path,
         "score": round(score, 6), "source": {"filename": version.original_filename,
         "sha256": version.sha256, "extraction_method": version.extraction_method}}
        for score, chunk, document, version in matches
    ]}

@router.post("/documents/{document_id}/archive", response_model=ArchiveOut)
def archive_document(document_id: UUID, db: Session = Depends(get_db), user: User = Depends(current_user)):
    document = scoped_document(db, user, document_id)
    project = scoped_project(db, user, document.project_id)
    if user.role != "admin" and not is_platform_admin(db, user) and project.owner_id != user.id:
        raise HTTPException(403, "Only the project owner or administrator may archive this document")
    document.status = "archived"
    record(db, user, "document.archived", "document", str(document.id), organization_id=document.organization_id)
    db.commit()
    return {"id": document.id, "status": document.status}

