"""Enforce chunk organization and project consistency.

Revision ID: 0005_chunk_tenant_constraints
"""
from alembic import op

revision = "0005_chunk_tenant_constraints"
down_revision = "0004_chunk_element_references"
branch_labels = None
depends_on = None

def upgrade():
    op.create_foreign_key("fk_chunks_document_org", "document_chunks", "documents", ["document_id", "organization_id"], ["id", "organization_id"], ondelete="CASCADE")
    op.create_foreign_key("fk_chunks_project_org", "document_chunks", "projects", ["project_id", "organization_id"], ["id", "organization_id"], ondelete="CASCADE")

def downgrade():
    op.drop_constraint("fk_chunks_project_org", "document_chunks", type_="foreignkey")
    op.drop_constraint("fk_chunks_document_org", "document_chunks", type_="foreignkey")
