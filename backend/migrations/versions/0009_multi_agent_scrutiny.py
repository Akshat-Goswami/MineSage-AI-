"""Persist coordinated document scrutiny runs, candidates and findings."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0009_multi_agent_scrutiny"
down_revision = "0008_assistant_conversations"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "scrutiny_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_type", sa.String(32), nullable=False),
        sa.Column("selected_version_ids", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="queued"),
        sa.Column("regulatory_state", sa.String(48), nullable=False, server_default="pending"),
        sa.Column("summary", sa.Text()),
        sa.Column("recommendation", sa.JSON()),
        sa.Column("error_code", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(["project_id", "organization_id"], ["projects.id", "projects.organization_id"], ondelete="CASCADE", name="fk_scrutiny_runs_project_org"),
        sa.ForeignKeyConstraint(["created_by", "organization_id"], ["users.id", "users.organization_id"], ondelete="RESTRICT", name="fk_scrutiny_runs_creator_org"),
        sa.UniqueConstraint("id", "organization_id", "project_id", name="uq_scrutiny_runs_scope"),
        sa.CheckConstraint("status IN ('queued','running','completed','failed')", name="ck_scrutiny_runs_status"),
    )
    op.create_index("ix_scrutiny_runs_project_created", "scrutiny_runs", ["organization_id", "project_id", "created_at"])

    op.create_table(
        "scrutiny_candidates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("candidate_name", sa.String(300), nullable=False),
        sa.Column("compliance_status", sa.String(32), nullable=False, server_default="insufficient_information"),
        sa.Column("technical_score", sa.Integer()),
        sa.Column("eligible", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("rank", sa.Integer()),
        sa.Column("summary", sa.Text()),
        sa.Column("technical_assessment", sa.JSON()),
        sa.ForeignKeyConstraint(["run_id", "organization_id", "project_id"], ["scrutiny_runs.id", "scrutiny_runs.organization_id", "scrutiny_runs.project_id"], ondelete="CASCADE", name="fk_scrutiny_candidates_run_scope"),
        sa.ForeignKeyConstraint(["document_id", "organization_id"], ["documents.id", "documents.organization_id"], ondelete="CASCADE", name="fk_scrutiny_candidates_document_org"),
        sa.ForeignKeyConstraint(["document_version_id", "document_id"], ["document_versions.id", "document_versions.document_id"], ondelete="CASCADE", name="fk_scrutiny_candidates_version_document"),
        sa.UniqueConstraint("run_id", "document_version_id", name="uq_scrutiny_candidate_version"),
        sa.UniqueConstraint("id", "run_id", "organization_id", "project_id", name="uq_scrutiny_candidates_scope"),
    )
    op.create_index("ix_scrutiny_candidates_run", "scrutiny_candidates", ["run_id", "rank"])

    op.create_table(
        "scrutiny_findings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("candidate_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("agent", sa.String(48), nullable=False),
        sa.Column("requirement_id", sa.String(160)),
        sa.Column("classification", sa.String(32), nullable=False),
        sa.Column("severity", sa.String(24), nullable=False, server_default="informational"),
        sa.Column("mandatory_requirement", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("proposal_evidence", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("regulatory_evidence", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("corrective_action", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["candidate_id", "run_id", "organization_id", "project_id"], ["scrutiny_candidates.id", "scrutiny_candidates.run_id", "scrutiny_candidates.organization_id", "scrutiny_candidates.project_id"], ondelete="CASCADE", name="fk_scrutiny_findings_candidate_scope"),
        sa.CheckConstraint("classification IN ('compliant','non_compliant','partially_compliant','insufficient_information','not_applicable')", name="ck_scrutiny_finding_classification"),
        sa.CheckConstraint("severity IN ('critical','high','medium','low','informational')", name="ck_scrutiny_finding_severity"),
    )
    op.create_index("ix_scrutiny_findings_run_class", "scrutiny_findings", ["run_id", "classification", "severity"])


def downgrade():
    op.drop_index("ix_scrutiny_findings_run_class", table_name="scrutiny_findings")
    op.drop_table("scrutiny_findings")
    op.drop_index("ix_scrutiny_candidates_run", table_name="scrutiny_candidates")
    op.drop_table("scrutiny_candidates")
    op.drop_index("ix_scrutiny_runs_project_created", table_name="scrutiny_runs")
    op.drop_table("scrutiny_runs")
