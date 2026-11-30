"""Persist heading hierarchy extracted from source documents.

Revision ID: 0006_document_heading_levels
"""
from alembic import op
import sqlalchemy as sa

revision = "0006_document_heading_levels"
down_revision = "0005_chunk_tenant_constraints"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("document_elements", sa.Column("heading_level", sa.Integer(), nullable=True))

def downgrade():
    op.drop_column("document_elements", "heading_level")
