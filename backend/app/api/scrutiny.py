from uuid import UUID
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import current_user
from app.core.authorization import project_access
from app.db.session import get_db
from app.models.documents import Document, DocumentVersion, ScrutinyRun
from app.models.entities import User
from app.schemas.scrutiny import ScrutinyStart
from app.services.llm_provider import LLMProviderError
from app.services.scrutiny import execute_scrutiny, scrutiny_out

router = APIRouter(prefix="/projects/{project_id}/scrutiny", tags=["scrutiny"])


@router.post("", status_code=201)
def start_scrutiny(project_id: UUID, data: ScrutinyStart, db: Session = Depends(get_db), user: User = Depends(current_user)):
    project = project_access(db, user, project_id, write=True)
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=5)
    recent_runs = db.scalar(select(func.count(ScrutinyRun.id)).where(
        ScrutinyRun.created_by == user.id, ScrutinyRun.created_at >= cutoff,
    )) or 0
    if recent_runs >= 2:
        raise HTTPException(429, "Scrutiny run limit reached. Wait five minutes before starting another run.")
    if len(set(data.version_ids)) != len(data.version_ids):
        raise HTTPException(422, "Duplicate document versions are not allowed")
    rows = db.execute(select(DocumentVersion, Document).join(Document, Document.id == DocumentVersion.document_id)
        .where(DocumentVersion.id.in_(data.version_ids), Document.project_id == project.id,
               Document.organization_id == project.organization_id,
               Document.status == "active", DocumentVersion.processing_status == "completed")).all()
    if len(rows) != len(data.version_ids):
        raise HTTPException(404, "One or more processed document versions were not found in this project")
    versions = [row[0] for row in rows]
    try:
        return execute_scrutiny(db, user, project, versions, data.document_type)
    except LLMProviderError as exc:
        raise HTTPException(503, detail={"code": exc.code, "message": str(exc)}) from None


@router.get("")
def list_scrutiny_runs(project_id: UUID, db: Session = Depends(get_db), user: User = Depends(current_user)):
    project = project_access(db, user, project_id)
    runs = db.scalars(select(ScrutinyRun).where(
        ScrutinyRun.organization_id == project.organization_id,
        ScrutinyRun.project_id == project.id,
    ).order_by(ScrutinyRun.created_at.desc()).limit(50)).all()
    return [scrutiny_out(db, run) for run in runs]


@router.get("/{run_id}")
def get_scrutiny_run(project_id: UUID, run_id: UUID, db: Session = Depends(get_db), user: User = Depends(current_user)):
    project = project_access(db, user, project_id)
    run = db.scalar(select(ScrutinyRun).where(
        ScrutinyRun.id == run_id, ScrutinyRun.project_id == project.id,
        ScrutinyRun.organization_id == project.organization_id,
    ))
    if not run:
        raise HTTPException(404, "Scrutiny run not found")
    return scrutiny_out(db, run)
