from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.core.auth import current_user
from app.core.authorization import is_platform_admin, project_access
from app.db.session import get_db
from app.models.entities import AuditLog, Project, User
from app.models.documents import Document
from app.schemas.projects import DashboardStats, ProjectCreate, ProjectOut, ProjectUpdate
from app.services.audit import record

router = APIRouter(tags=["projects"])


def project_query(db: Session, user: User, project_id: UUID) -> Project:
    return project_access(db, user, project_id)


@router.get("/projects", response_model=list[ProjectOut])
def list_projects(db: Session = Depends(get_db), user: User = Depends(current_user), include_archived: bool = False, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    query = select(Project).order_by(Project.updated_at.desc()).limit(limit).offset(offset)
    if not is_platform_admin(db, user):
        query = query.where(Project.organization_id == user.organization_id)
        if user.role == "mining_company":
            from app.models.entities import ProjectMember
            query = query.where((Project.owner_id == user.id) | Project.members.any(ProjectMember.user_id == user.id))
    if not include_archived:
        query = query.where(Project.status != "archived")
    return list(db.scalars(query))


@router.post("/projects", response_model=ProjectOut, status_code=201)
def create_project(data: ProjectCreate, db: Session = Depends(get_db), user: User = Depends(current_user)):
    project = Project(**data.model_dump(), organization_id=user.organization_id, owner_id=user.id)
    db.add(project)
    db.flush()
    record(db, user, "project.created", "project", str(project.id))
    db.commit()
    db.refresh(project)
    return project


@router.get("/projects/{project_id}", response_model=ProjectOut)
def get_project(project_id: UUID, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return project_query(db, user, project_id)


@router.patch("/projects/{project_id}", response_model=ProjectOut)
def update_project(project_id: UUID, data: ProjectUpdate, db: Session = Depends(get_db), user: User = Depends(current_user)):
    project = project_query(db, user, project_id)
    from app.models.entities import ProjectMember
    member = db.get(ProjectMember, (project.id, user.id))
    if user.role not in {"admin", "technical_reviewer"} and not is_platform_admin(db, user) and project.owner_id != user.id and not (member and member.role in {"editor", "reviewer"}):
        raise HTTPException(403, "Only the owner, reviewer, or administrator may update this project")
    for key, value in data.model_dump(exclude_unset=True).items():
        if value is None and key != "description":
            raise HTTPException(422, f"{key} cannot be null")
        setattr(project, key, value)
    record(db, user, "project.updated", "project", str(project.id), organization_id=project.organization_id)
    db.commit()
    db.refresh(project)
    return project


@router.post("/projects/{project_id}/archive", response_model=ProjectOut)
def archive_project(project_id: UUID, db: Session = Depends(get_db), user: User = Depends(current_user)):
    project = project_query(db, user, project_id)
    if user.role != "admin" and not is_platform_admin(db, user) and project.owner_id != user.id:
        raise HTTPException(403, "Only the project owner or administrator may archive it")
    project.status = "archived"
    record(db, user, "project.archived", "project", str(project.id), organization_id=project.organization_id)
    db.commit()
    db.refresh(project)
    return project


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: UUID, db: Session = Depends(get_db), user: User = Depends(current_user)):
    project = project_query(db, user, project_id)
    if user.role != "admin" and not is_platform_admin(db, user):
        raise HTTPException(403, "Project deletion is reserved for administrators")
    record(db, user, "project.deleted", "project", str(project.id), organization_id=project.organization_id)
    db.delete(project)
    db.commit()


@router.get("/dashboard/stats", response_model=DashboardStats)
def dashboard_stats(db: Session = Depends(get_db), user: User = Depends(current_user)):
    query = select(func.count(Project.id)).where(Project.status != "archived")
    if not is_platform_admin(db, user):
        query = query.where(Project.organization_id == user.organization_id)
    count = db.scalar(query) or 0
    documents_query = select(func.count(Document.id)).where(Document.status == "active")
    if not is_platform_admin(db, user):
        documents_query = documents_query.where(Document.organization_id == user.organization_id)
    document_count = db.scalar(documents_query) or 0
    activity_query = select(AuditLog).where(AuditLog.organization_id == user.organization_id).order_by(AuditLog.created_at.desc()).limit(5)
    activity = db.scalars(activity_query).all()
    recent = [{"action": item.action, "resource_type": item.resource_type, "resource_id": item.resource_id, "created_at": item.created_at.isoformat() if item.created_at else None} for item in activity]
    return DashboardStats(total_projects=count, total_documents=document_count, pending_scrutiny=None, completed_scrutiny=None, critical_findings=None, recent_activity=recent)
