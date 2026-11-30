import uuid
from datetime import date, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, JSON, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.entities import new_id


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        ForeignKeyConstraint(["project_id", "organization_id"], ["projects.id", "projects.organization_id"], ondelete="CASCADE", name="fk_documents_project_org"),
        UniqueConstraint("id", "organization_id", name="uq_documents_id_org"),
        Index("ix_documents_project_created", "project_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active", server_default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class DocumentVersion(Base):
    __tablename__ = "document_versions"
    __table_args__ = (
        ForeignKeyConstraint(["document_id", "organization_id"], ["documents.id", "documents.organization_id"], ondelete="CASCADE", name="fk_document_versions_document_org"),
        UniqueConstraint("document_id", "version_number", name="uq_document_version_number"),
        UniqueConstraint("id", "document_id", name="uq_document_versions_id_document"),
        Index("ix_document_versions_document_created", "document_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    media_type: Mapped[str] = mapped_column(String(120), nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    processing_status: Mapped[str] = mapped_column(String(32), nullable=False, default="uploaded", server_default="uploaded")
    extraction_method: Mapped[str | None] = mapped_column(String(32))
    error_code: Mapped[str | None] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class StoredFile(Base):
    __tablename__ = "stored_files"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    document_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document_versions.id", ondelete="CASCADE"), unique=True, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"
    __table_args__ = (UniqueConstraint("document_version_id", "pipeline_version", name="uq_processing_version_pipeline"), Index("ix_processing_jobs_status_created", "status", "created_at"))
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    document_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False)
    pipeline_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3, server_default="3")
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(String(300))
    processing_task_id: Mapped[str | None] = mapped_column(String(64))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ExtractedPage(Base):
    __tablename__ = "extracted_pages"
    __table_args__ = (UniqueConstraint("document_version_id", "page_number", name="uq_extracted_page_number"), Index("ix_extracted_pages_version", "document_version_id", "page_number"))
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    document_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    extraction_method: Mapped[str] = mapped_column(String(32), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    metadata_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class DocumentElement(Base):
    __tablename__ = "document_elements"
    __table_args__ = (UniqueConstraint("page_id", "element_index", name="uq_document_element_position"), Index("ix_document_elements_page", "page_id", "element_index"))
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    page_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("extracted_pages.id", ondelete="CASCADE"), nullable=False)
    element_index: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    heading: Mapped[str | None] = mapped_column(String(500))
    heading_level: Mapped[int | None] = mapped_column(Integer)
    bbox: Mapped[list | None] = mapped_column(JSON)
    table_data: Mapped[list | None] = mapped_column(JSON)


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        ForeignKeyConstraint(["document_version_id", "document_id"], ["document_versions.id", "document_versions.document_id"], ondelete="CASCADE", name="fk_chunks_version_document"),
        ForeignKeyConstraint(["document_id", "organization_id"], ["documents.id", "documents.organization_id"], ondelete="CASCADE", name="fk_chunks_document_org"),
        ForeignKeyConstraint(["project_id", "organization_id"], ["projects.id", "projects.organization_id"], ondelete="CASCADE", name="fk_chunks_project_org"),
        Index("ix_document_chunks_scope", "organization_id", "project_id", "document_id"),
        UniqueConstraint("document_version_id", "chunk_index", name="uq_document_chunk_position"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    document_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    page_start: Mapped[int] = mapped_column(Integer, nullable=False)
    page_end: Mapped[int] = mapped_column(Integer, nullable=False)
    section_path: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    source_element_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    extraction_methods: Mapped[list] = mapped_column(JSON, nullable=False, default=list)


class DocumentChunkElement(Base):
    __tablename__ = "document_chunk_elements"
    __table_args__ = (Index("ix_document_chunk_elements_element", "document_element_id"),)
    document_chunk_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document_chunks.id", ondelete="CASCADE"), primary_key=True)
    document_element_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document_elements.id", ondelete="CASCADE"), primary_key=True)
    element_order: Mapped[int] = mapped_column(Integer, nullable=False)


class Embedding(Base):
    __tablename__ = "embeddings"
    __table_args__ = (UniqueConstraint("chunk_id", "model_name", name="uq_embedding_chunk_model"), CheckConstraint("dimensions = 384", name="ck_embedding_dimensions_384"))
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    chunk_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document_chunks.id", ondelete="CASCADE"), nullable=False)
    model_name: Mapped[str] = mapped_column(String(160), nullable=False)
    dimensions: Mapped[int] = mapped_column(Integer, nullable=False)
    vector: Mapped[list[float]] = mapped_column(Vector(384), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class RegulatoryDocument(Base):
    __tablename__ = "regulatory_documents"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    issuing_authority: Mapped[str] = mapped_column(String(300), nullable=False)
    source_url: Mapped[str] = mapped_column(String(1200), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class RegulatoryVersion(Base):
    __tablename__ = "regulatory_versions"
    __table_args__ = (UniqueConstraint("regulatory_document_id", "version_identifier", name="uq_regulatory_version_identifier"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    regulatory_document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("regulatory_documents.id", ondelete="CASCADE"), nullable=False)
    version_identifier: Mapped[str] = mapped_column(String(120), nullable=False)
    publication_date: Mapped[date | None] = mapped_column(Date)
    effective_date: Mapped[date | None] = mapped_column(Date)
    supersedes_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("regulatory_versions.id", ondelete="SET NULL"))
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False, default="unverified", server_default="unverified")
    approval_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending", server_default="pending")
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class RegulatoryProvision(Base):
    __tablename__ = "regulatory_provisions"
    __table_args__ = (UniqueConstraint("regulatory_version_id", "provision_number", name="uq_regulatory_provision_number"), Index("ix_regulatory_provisions_version", "regulatory_version_id"))
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    regulatory_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("regulatory_versions.id", ondelete="CASCADE"), nullable=False)
    provision_number: Mapped[str] = mapped_column(String(120), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer)
    section_title: Mapped[str | None] = mapped_column(String(500))
    applicability_metadata: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class RegulatoryApproval(Base):
    __tablename__ = "regulatory_approvals"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    regulatory_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("regulatory_versions.id", ondelete="CASCADE"), nullable=False)
    administrator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    comments: Mapped[str | None] = mapped_column(String(2000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Conversation(Base):
    __tablename__ = "assistant_conversations"
    __table_args__ = (
        ForeignKeyConstraint(["project_id", "organization_id"], ["projects.id", "projects.organization_id"], ondelete="CASCADE", name="fk_conversations_project_org"),
        ForeignKeyConstraint(["owner_id", "organization_id"], ["users.id", "users.organization_id"], ondelete="CASCADE", name="fk_conversations_owner_org"),
        Index("ix_conversations_project_updated", "organization_id", "project_id", "updated_at"),
        UniqueConstraint("id", "organization_id", "project_id", name="uq_conversations_scope"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="New conversation")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
    messages: Mapped[list["ConversationMessage"]] = relationship(back_populates="conversation", cascade="all, delete-orphan", order_by="ConversationMessage.created_at")


class ConversationMessage(Base):
    __tablename__ = "assistant_messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="ck_assistant_message_role"),
        Index("ix_assistant_messages_conversation_created", "conversation_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("assistant_conversations.id", ondelete="CASCADE"), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    citations: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    conversation: Mapped[Conversation] = relationship(back_populates="messages")


class ScrutinyRun(Base):
    __tablename__ = "scrutiny_runs"
    __table_args__ = (
        ForeignKeyConstraint(["project_id", "organization_id"], ["projects.id", "projects.organization_id"], ondelete="CASCADE", name="fk_scrutiny_runs_project_org"),
        ForeignKeyConstraint(["created_by", "organization_id"], ["users.id", "users.organization_id"], ondelete="RESTRICT", name="fk_scrutiny_runs_creator_org"),
        UniqueConstraint("id", "organization_id", "project_id", name="uq_scrutiny_runs_scope"),
        CheckConstraint("status IN ('queued','running','completed','failed')", name="ck_scrutiny_runs_status"),
        Index("ix_scrutiny_runs_project_created", "organization_id", "project_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    document_type: Mapped[str] = mapped_column(String(32), nullable=False)
    selected_version_ids: Mapped[list] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued", server_default="queued")
    regulatory_state: Mapped[str] = mapped_column(String(48), nullable=False, default="pending", server_default="pending")
    summary: Mapped[str | None] = mapped_column(Text)
    recommendation: Mapped[dict | None] = mapped_column(JSON)
    error_code: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ScrutinyCandidate(Base):
    __tablename__ = "scrutiny_candidates"
    __table_args__ = (
        ForeignKeyConstraint(["run_id", "organization_id", "project_id"], ["scrutiny_runs.id", "scrutiny_runs.organization_id", "scrutiny_runs.project_id"], ondelete="CASCADE", name="fk_scrutiny_candidates_run_scope"),
        ForeignKeyConstraint(["document_id", "organization_id"], ["documents.id", "documents.organization_id"], ondelete="CASCADE", name="fk_scrutiny_candidates_document_org"),
        ForeignKeyConstraint(["document_version_id", "document_id"], ["document_versions.id", "document_versions.document_id"], ondelete="CASCADE", name="fk_scrutiny_candidates_version_document"),
        UniqueConstraint("run_id", "document_version_id", name="uq_scrutiny_candidate_version"),
        UniqueConstraint("id", "run_id", "organization_id", "project_id", name="uq_scrutiny_candidates_scope"),
        Index("ix_scrutiny_candidates_run", "run_id", "rank"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    document_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    candidate_name: Mapped[str] = mapped_column(String(300), nullable=False)
    compliance_status: Mapped[str] = mapped_column(String(32), nullable=False, default="insufficient_information", server_default="insufficient_information")
    technical_score: Mapped[int | None] = mapped_column(Integer)
    eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    rank: Mapped[int | None] = mapped_column(Integer)
    summary: Mapped[str | None] = mapped_column(Text)
    technical_assessment: Mapped[dict | None] = mapped_column(JSON)


class ScrutinyFinding(Base):
    __tablename__ = "scrutiny_findings"
    __table_args__ = (
        ForeignKeyConstraint(["candidate_id", "run_id", "organization_id", "project_id"], ["scrutiny_candidates.id", "scrutiny_candidates.run_id", "scrutiny_candidates.organization_id", "scrutiny_candidates.project_id"], ondelete="CASCADE", name="fk_scrutiny_findings_candidate_scope"),
        CheckConstraint("classification IN ('compliant','non_compliant','partially_compliant','insufficient_information','not_applicable')", name="ck_scrutiny_finding_classification"),
        CheckConstraint("severity IN ('critical','high','medium','low','informational')", name="ck_scrutiny_finding_severity"),
        Index("ix_scrutiny_findings_run_class", "run_id", "classification", "severity"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    candidate_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    agent: Mapped[str] = mapped_column(String(48), nullable=False)
    requirement_id: Mapped[str | None] = mapped_column(String(160))
    classification: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(24), nullable=False, default="informational", server_default="informational")
    mandatory_requirement: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    proposal_evidence: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    regulatory_evidence: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    corrective_action: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
