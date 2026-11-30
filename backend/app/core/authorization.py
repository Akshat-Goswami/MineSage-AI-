from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import PlatformAdministrator, Project, ProjectMember, User


def is_platform_admin(db: Session, user: User) -> bool:
    return db.get(PlatformAdministrator, user.id) is not None


def project_access(db: Session, user: User, project_id: UUID, *, write: bool = False) -> Project:
    """Resolve project only inside caller's organization unless explicitly platform-admin."""
    query = select(Project).where(Project.id == project_id)
    platform_admin = is_platform_admin(db, user)
    if not platform_admin:
        query = query.where(Project.organization_id == user.organization_id)
    project = db.scalar(query)
    if project is None:
        raise HTTPException(404, "Project not found")

    if platform_admin or user.role == "admin" or project.owner_id == user.id:
        return project

    membership = db.get(ProjectMember, (project.id, user.id))
    if membership:
        if not write or membership.role in {"editor", "reviewer"}:
            return project

    # Reviewers can review projects across their organization; ordinary org users
    # must be explicitly added as project members or be its owner.
    if user.role == "technical_reviewer":
        return project
    raise HTTPException(403 if project.organization_id == user.organization_id else 404,
                        "Project access is not permitted")


def require_org_admin(db: Session, user: User) -> None:
    if user.role != "admin" and not is_platform_admin(db, user):
        raise HTTPException(403, "Organization administrator access required")
