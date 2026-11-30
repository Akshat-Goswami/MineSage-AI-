"""Add explicit platform-admin grants and tenant-safe project ownership/membership.

Revision ID: 0007_authorization_boundaries
"""
from alembic import context, op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0007_authorization_boundaries"
down_revision = "0006_document_heading_levels"
branch_labels = None
depends_on = None


def upgrade():
    if not context.is_offline_mode():
        bind = op.get_bind()
        # Preserve all rows while making malformed historical cross-org associations
        # a visible migration failure instead of silently deleting or reassigning them.
        bad_owner = bind.execute(sa.text("""SELECT count(*) FROM projects p JOIN users u ON u.id=p.owner_id
          WHERE p.organization_id <> u.organization_id""")).scalar_one()
        bad_member = bind.execute(sa.text("""SELECT count(*) FROM project_members pm
          JOIN projects p ON p.id=pm.project_id JOIN users u ON u.id=pm.user_id
          WHERE p.organization_id <> u.organization_id""")).scalar_one()
        if bad_owner or bad_member:
            raise RuntimeError("Cannot enforce tenant constraints: cross-organization project owner/member rows exist")

    op.create_unique_constraint("uq_users_id_org", "users", ["id", "organization_id"])
    op.drop_constraint("projects_owner_id_fkey", "projects", type_="foreignkey")
    op.create_foreign_key("fk_projects_owner_org", "projects", "users", ["owner_id", "organization_id"], ["id", "organization_id"], ondelete="RESTRICT")

    op.add_column("project_members", sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.execute("""UPDATE project_members pm SET organization_id=p.organization_id
      FROM projects p WHERE p.id=pm.project_id""")
    op.alter_column("project_members", "organization_id", nullable=False)
    op.drop_constraint("project_members_project_id_fkey", "project_members", type_="foreignkey")
    op.drop_constraint("project_members_user_id_fkey", "project_members", type_="foreignkey")
    op.create_foreign_key("fk_project_members_project_org", "project_members", "projects", ["project_id", "organization_id"], ["id", "organization_id"], ondelete="CASCADE")
    op.create_foreign_key("fk_project_members_user_org", "project_members", "users", ["user_id", "organization_id"], ["id", "organization_id"], ondelete="CASCADE")

    op.create_table(
        "platform_administrators",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("assigned_by", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # Previous "verified" status meant an admin manually approved entered text.
    # Preserve records, but rename the status so it cannot be mistaken for
    # independent verification by the application or a future agent.
    op.execute("UPDATE regulatory_versions SET verification_status='admin_reviewed' WHERE verification_status='verified'")


def downgrade():
    op.execute("UPDATE regulatory_versions SET verification_status='unverified' WHERE verification_status='admin_reviewed'")
    op.drop_table("platform_administrators")
    op.drop_constraint("fk_project_members_user_org", "project_members", type_="foreignkey")
    op.drop_constraint("fk_project_members_project_org", "project_members", type_="foreignkey")
    op.create_foreign_key("project_members_user_id_fkey", "project_members", "users", ["user_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("project_members_project_id_fkey", "project_members", "projects", ["project_id"], ["id"], ondelete="CASCADE")
    op.drop_column("project_members", "organization_id")
    op.drop_constraint("fk_projects_owner_org", "projects", type_="foreignkey")
    op.create_foreign_key("projects_owner_id_fkey", "projects", "users", ["owner_id"], ["id"], ondelete="RESTRICT")
    op.drop_constraint("uq_users_id_org", "users", type_="unique")
