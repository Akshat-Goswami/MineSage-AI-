from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class DocumentVersionOut(BaseModel):
    id: UUID
    document_id: UUID
    version_number: int
    original_filename: str
    media_type: str
    byte_size: int
    sha256: str
    processing_status: str
    extraction_method: str | None
    error_code: str | None
    created_at: datetime | None


class UploadOut(BaseModel):
    document_id: UUID
    version: DocumentVersionOut
    job_id: UUID
    job_status: str


class DocumentListOut(BaseModel):
    id: UUID
    title: str
    category: str
    status: str
    created_at: datetime | None
    latest_version: DocumentVersionOut


class DocumentOut(BaseModel):
    id: UUID
    project_id: UUID
    title: str
    category: str
    status: str
    versions: list[DocumentVersionOut]


class ExtractedPageOut(BaseModel):
    page_number: int
    extraction_method: str
    text: str


class PagesOut(BaseModel):
    version: DocumentVersionOut
    pages: list[ExtractedPageOut]


class ArchiveOut(BaseModel):
    id: UUID
    status: str


class ProcessingStatusOut(BaseModel):
    document_id: UUID
    version_id: UUID
    processing_status: str
    job_status: str | None
    error_code: str | None
    updated_at: datetime | None
