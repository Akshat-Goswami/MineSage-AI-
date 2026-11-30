"""Document intelligence and regulatory provenance foundation.

Revision ID: 0002_document_intelligence
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from pgvector.sqlalchemy import Vector

revision = "0002_document_intelligence"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    op.create_unique_constraint("uq_projects_id_org", "projects", ["id", "organization_id"])
    op.create_table("documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False), sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False), sa.Column("owner_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False), sa.Column("title", sa.String(300), nullable=False), sa.Column("category", sa.String(64), nullable=False), sa.Column("status", sa.String(32), nullable=False, server_default="active"), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), sa.ForeignKeyConstraint(["project_id", "organization_id"], ["projects.id", "projects.organization_id"], ondelete="CASCADE", name="fk_documents_project_org"), sa.UniqueConstraint("id", "organization_id", name="uq_documents_id_org"))
    op.create_index("ix_documents_project_created", "documents", ["project_id", "created_at"])
    op.create_table("document_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False), sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False), sa.Column("version_number", sa.Integer(), nullable=False), sa.Column("original_filename", sa.String(255), nullable=False), sa.Column("media_type", sa.String(120), nullable=False), sa.Column("byte_size", sa.Integer(), nullable=False), sa.Column("sha256", sa.String(64), nullable=False), sa.Column("processing_status", sa.String(32), nullable=False, server_default="uploaded"), sa.Column("extraction_method", sa.String(32)), sa.Column("error_code", sa.String(64)), sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), sa.ForeignKeyConstraint(["document_id", "organization_id"], ["documents.id", "documents.organization_id"], ondelete="CASCADE", name="fk_document_versions_document_org"), sa.UniqueConstraint("document_id", "version_number", name="uq_document_version_number"), sa.UniqueConstraint("id", "document_id", name="uq_document_versions_id_document"))
    op.create_index("ix_document_versions_sha256", "document_versions", ["sha256"])
    op.create_index("ix_document_versions_document_created", "document_versions", ["document_id", "created_at"])
    op.create_table("stored_files", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("document_version_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False, unique=True), sa.Column("storage_key", sa.String(160), nullable=False, unique=True), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_table("processing_jobs", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("document_version_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False), sa.Column("pipeline_version", sa.String(32), nullable=False), sa.Column("status", sa.String(32), nullable=False), sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"), sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"), sa.Column("error_code", sa.String(64)), sa.Column("error_message", sa.String(300)), sa.Column("started_at", sa.DateTime(timezone=True)), sa.Column("completed_at", sa.DateTime(timezone=True)), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), sa.UniqueConstraint("document_version_id", "pipeline_version", name="uq_processing_version_pipeline"))
    op.create_index("ix_processing_jobs_status_created", "processing_jobs", ["status", "created_at"])
    op.create_table("extracted_pages", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("document_version_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False), sa.Column("page_number", sa.Integer(), nullable=False), sa.Column("extraction_method", sa.String(32), nullable=False), sa.Column("text", sa.Text(), nullable=False), sa.Column("metadata_json", sa.JSON(), nullable=False), sa.UniqueConstraint("document_version_id", "page_number", name="uq_extracted_page_number"))
    op.create_index("ix_extracted_pages_version", "extracted_pages", ["document_version_id", "page_number"])
    op.create_table("document_elements", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("page_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("extracted_pages.id", ondelete="CASCADE"), nullable=False), sa.Column("element_index", sa.Integer(), nullable=False), sa.Column("kind", sa.String(24), nullable=False), sa.Column("text", sa.Text(), nullable=False), sa.Column("heading", sa.String(500)), sa.Column("bbox", sa.JSON()), sa.Column("table_data", sa.JSON()), sa.UniqueConstraint("page_id", "element_index", name="uq_document_element_position"))
    op.create_index("ix_document_elements_page", "document_elements", ["page_id", "element_index"])
    op.create_table("document_chunks", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("document_version_id", postgresql.UUID(as_uuid=True), nullable=False), sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False), sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False), sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False), sa.Column("chunk_index", sa.Integer(), nullable=False), sa.Column("text", sa.Text(), nullable=False), sa.Column("page_start", sa.Integer(), nullable=False), sa.Column("page_end", sa.Integer(), nullable=False), sa.Column("section_path", sa.JSON(), nullable=False), sa.Column("source_element_ids", sa.JSON(), nullable=False), sa.Column("extraction_methods", sa.JSON(), nullable=False), sa.ForeignKeyConstraint(["document_version_id", "document_id"], ["document_versions.id", "document_versions.document_id"], ondelete="CASCADE", name="fk_chunks_version_document"), sa.UniqueConstraint("document_version_id", "chunk_index", name="uq_document_chunk_position"))
    op.create_index("ix_document_chunks_scope", "document_chunks", ["organization_id", "project_id", "document_id"])
    op.execute("CREATE INDEX ix_document_chunks_fts ON document_chunks USING gin (to_tsvector('simple', text))")
    op.create_table("embeddings", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("chunk_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("document_chunks.id", ondelete="CASCADE"), nullable=False), sa.Column("model_name", sa.String(160), nullable=False), sa.Column("dimensions", sa.Integer(), nullable=False), sa.Column("vector", Vector(384), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), sa.CheckConstraint("dimensions = 384", name="ck_embedding_dimensions_384"), sa.UniqueConstraint("chunk_id", "model_name", name="uq_embedding_chunk_model"))
    op.create_index("ix_embeddings_vector_cosine", "embeddings", ["vector"], postgresql_using="ivfflat", postgresql_ops={"vector": "vector_cosine_ops"})
    op.create_table("regulatory_documents", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("title", sa.String(500), nullable=False), sa.Column("issuing_authority", sa.String(300), nullable=False), sa.Column("source_url", sa.String(1200), nullable=False), sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_table("regulatory_versions", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("regulatory_document_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("regulatory_documents.id", ondelete="CASCADE"), nullable=False), sa.Column("version_identifier", sa.String(120), nullable=False), sa.Column("publication_date", sa.Date()), sa.Column("effective_date", sa.Date()), sa.Column("supersedes_version_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("regulatory_versions.id", ondelete="SET NULL")), sa.Column("verification_status", sa.String(32), nullable=False, server_default="unverified"), sa.Column("approval_status", sa.String(32), nullable=False, server_default="pending"), sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), sa.UniqueConstraint("regulatory_document_id", "version_identifier", name="uq_regulatory_version_identifier"))
    op.create_table("regulatory_provisions", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("regulatory_version_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("regulatory_versions.id", ondelete="CASCADE"), nullable=False), sa.Column("provision_number", sa.String(120), nullable=False), sa.Column("text", sa.Text(), nullable=False), sa.Column("page_number", sa.Integer()), sa.Column("section_title", sa.String(500)), sa.Column("applicability_metadata", sa.JSON(), nullable=False), sa.UniqueConstraint("regulatory_version_id", "provision_number", name="uq_regulatory_provision_number"))
    op.create_index("ix_regulatory_provisions_version", "regulatory_provisions", ["regulatory_version_id"])
    op.create_table("regulatory_approvals", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("regulatory_version_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("regulatory_versions.id", ondelete="CASCADE"), nullable=False), sa.Column("administrator_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False), sa.Column("status", sa.String(24), nullable=False), sa.Column("comments", sa.String(2000)), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))


def downgrade():
    op.drop_table("regulatory_approvals")
    op.drop_index("ix_regulatory_provisions_version", table_name="regulatory_provisions")
    op.drop_table("regulatory_provisions")
    op.drop_table("regulatory_versions")
    op.drop_table("regulatory_documents")
    op.drop_index("ix_embeddings_vector_cosine", table_name="embeddings")
    op.drop_table("embeddings")
    op.drop_index("ix_document_chunks_scope", table_name="document_chunks")
    op.execute("DROP INDEX IF EXISTS ix_document_chunks_fts")
    op.drop_table("document_chunks")
    op.drop_index("ix_document_elements_page", table_name="document_elements")
    op.drop_table("document_elements")
    op.drop_index("ix_extracted_pages_version", table_name="extracted_pages")
    op.drop_table("extracted_pages")
    op.drop_index("ix_processing_jobs_status_created", table_name="processing_jobs")
    op.drop_table("processing_jobs")
    op.drop_table("stored_files")
    op.drop_index("ix_document_versions_document_created", table_name="document_versions")
    op.drop_index("ix_document_versions_sha256", table_name="document_versions")
    op.drop_table("document_versions")
    op.drop_index("ix_documents_project_created", table_name="documents")
    op.drop_table("documents")
    op.drop_constraint("uq_projects_id_org", "projects", type_="unique")
