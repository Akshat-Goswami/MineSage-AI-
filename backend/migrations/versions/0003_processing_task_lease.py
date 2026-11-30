"""Track Celery delivery identity for safe worker-loss recovery.

Revision ID: 0003_processing_task_lease
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_processing_task_lease"
down_revision = "0002_document_intelligence"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("processing_jobs", sa.Column("processing_task_id", sa.String(64), nullable=True))

def downgrade():
    op.drop_column("processing_jobs", "processing_task_id")
