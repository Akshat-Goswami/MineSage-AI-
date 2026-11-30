"""Enforce chunk to extracted-element provenance references.

Revision ID: 0004_chunk_element_references
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0004_chunk_element_references"
down_revision = "0003_processing_task_lease"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("document_chunk_elements",
        sa.Column("document_chunk_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("document_chunks.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("document_element_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("document_elements.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("element_order", sa.Integer(), nullable=False))
    op.create_index("ix_document_chunk_elements_element", "document_chunk_elements", ["document_element_id"])

def downgrade():
    op.drop_index("ix_document_chunk_elements_element", table_name="document_chunk_elements")
    op.drop_table("document_chunk_elements")
