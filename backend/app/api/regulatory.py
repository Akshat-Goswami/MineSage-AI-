from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AnyHttpUrl, BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import current_user
from app.core.authorization import is_platform_admin
from app.db.session import get_db
from app.models.documents import RegulatoryApproval, RegulatoryDocument, RegulatoryProvision, RegulatoryVersion
from app.models.entities import User
from app.services.audit import record

router = APIRouter(tags=["regulatory"])


def require_platform_role(db: Session, user: User) -> None:
    if not is_platform_admin(db, user):
        raise HTTPException(403, "Platform administrator access required")


class ProvisionIn(BaseModel):
    number: str = Field(min_length=1, max_length=120)
    text: str = Field(min_length=1, max_length=20000)
    page_number: int | None = Field(default=None, ge=1)
    section_title: str | None = Field(default=None, max_length=500)
    applicability: dict = Field(default_factory=dict)


class RegulatoryIn(BaseModel):
    source_id: UUID | None = None
    title: str = Field(min_length=2, max_length=500)
    issuing_authority: str = Field(min_length=2, max_length=300)
    source_url: AnyHttpUrl
    version_identifier: str = Field(min_length=1, max_length=120)
    supersedes_version_id: UUID | None = None
    publication_date: date | None = None
    effective_date: date | None = None
    provisions: list[ProvisionIn] = Field(min_length=1, max_length=2000)


class ApprovalIn(BaseModel):
    comments: str | None = Field(default=None, max_length=2000)


@router.get("/admin/regulatory-sources")
def list_regulatory_sources(db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_platform_role(db, user)
    rows = db.execute(select(RegulatoryDocument, RegulatoryVersion).join(RegulatoryVersion, RegulatoryVersion.regulatory_document_id == RegulatoryDocument.id).order_by(RegulatoryVersion.ingested_at.desc())).all()
    return [{"source_id": source.id, "title": source.title, "issuing_authority": source.issuing_authority, "source_url": source.source_url, "version_id": version.id, "version_identifier": version.version_identifier, "verification_status": version.verification_status, "approval_status": version.approval_status, "ingested_at": version.ingested_at} for source, version in rows]


@router.post("/admin/regulatory-sources", status_code=201)
def add_regulatory_source(data: RegulatoryIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_platform_role(db, user)
    source = db.get(RegulatoryDocument, data.source_id) if data.source_id else None
    if data.source_id and not source:
        raise HTTPException(404, "Regulatory source not found")
    if source is None:
        source = RegulatoryDocument(title=data.title, issuing_authority=data.issuing_authority, source_url=str(data.source_url), created_by=user.id)
        db.add(source)
        db.flush()
    else:
        if (source.title, source.issuing_authority, source.source_url) != (data.title, data.issuing_authority, str(data.source_url)):
            raise HTTPException(422, "Source identity fields are immutable; create a new source record for a different official publication")
    supersedes = db.get(RegulatoryVersion, data.supersedes_version_id) if data.supersedes_version_id else None
    if data.supersedes_version_id and (not supersedes or supersedes.regulatory_document_id != source.id):
        raise HTTPException(422, "Superseded version must belong to this regulatory source")
    version = RegulatoryVersion(regulatory_document_id=source.id, version_identifier=data.version_identifier, publication_date=data.publication_date, effective_date=data.effective_date, supersedes_version_id=supersedes.id if supersedes else None, verification_status="unverified", approval_status="pending")
    db.add(version)
    db.flush()
    for provision in data.provisions:
        db.add(RegulatoryProvision(regulatory_version_id=version.id, provision_number=provision.number, text=provision.text, page_number=provision.page_number, section_title=provision.section_title, applicability_metadata=provision.applicability))
    record(db, user, "regulatory.source_ingested", "regulatory_version", str(version.id), {"source_id": str(source.id), "provisions": len(data.provisions)})
    db.commit()
    return {"source_id": source.id, "version_id": version.id, "verification_status": version.verification_status, "approval_status": version.approval_status, "provision_count": len(data.provisions)}


@router.get("/admin/regulatory-sources/{source_id}")
def regulatory_source_versions(source_id: UUID, db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_platform_role(db, user)
    source = db.get(RegulatoryDocument, source_id)
    if not source:
        raise HTTPException(404, "Regulatory source not found")
    versions = db.scalars(select(RegulatoryVersion).where(RegulatoryVersion.regulatory_document_id == source.id).order_by(RegulatoryVersion.ingested_at.desc())).all()
    return {"source_id": source.id, "title": source.title, "issuing_authority": source.issuing_authority, "source_url": source.source_url, "versions": [{"id": v.id, "version_identifier": v.version_identifier, "publication_date": v.publication_date, "effective_date": v.effective_date, "supersedes_version_id": v.supersedes_version_id, "verification_status": v.verification_status, "approval_status": v.approval_status, "ingested_at": v.ingested_at} for v in versions]}


@router.post("/admin/regulatory-sources/{version_id}/approve")
def approve_regulatory_source(version_id: UUID, data: ApprovalIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_platform_role(db, user)
    version = db.get(RegulatoryVersion, version_id)
    if not version:
        raise HTTPException(404, "Regulatory source version not found")
    # Explicit admin action confirms the supplied official-source metadata and provision text.
    version.verification_status = "admin_reviewed"
    version.approval_status = "approved"
    db.add(RegulatoryApproval(regulatory_version_id=version.id, administrator_id=user.id, status="approved", comments=data.comments))
    record(db, user, "regulatory.source_approved", "regulatory_version", str(version.id))
    db.commit()
    return {"version_id": version.id, "verification_status": version.verification_status, "approval_status": version.approval_status}


@router.get("/regulatory/provisions/search")
def search_verified_provisions(q: str, limit: int = 20, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if not q.strip() or len(q) > 500:
        raise HTTPException(422, "Search query must contain 1 to 500 characters")
    terms = set(q.lower().split())
    # Use an alias for the successor version so the correlated check compares the
    # candidate version against independently approved successors.
    from sqlalchemy.orm import aliased
    successor = aliased(RegulatoryVersion)
    superseded = select(successor.id).where(successor.supersedes_version_id == RegulatoryVersion.id, successor.verification_status.in_(("admin_reviewed", "source_verified")), successor.approval_status == "approved").exists()
    rows = db.execute(select(RegulatoryProvision, RegulatoryVersion, RegulatoryDocument).join(RegulatoryVersion, RegulatoryVersion.id == RegulatoryProvision.regulatory_version_id).join(RegulatoryDocument, RegulatoryDocument.id == RegulatoryVersion.regulatory_document_id).where(RegulatoryVersion.verification_status.in_(("admin_reviewed", "source_verified")), RegulatoryVersion.approval_status == "approved", ~superseded)).all()
    ranked = []
    for provision, version, source in rows:
        score = len(terms & set(provision.text.lower().split())) / max(1, len(terms))
        if score:
            ranked.append((score, provision, version, source))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return {"query": q, "authoritative": False, "review_status": "administrator_reviewed_content_only", "results": [{"provision_number": p.provision_number, "text": p.text, "page_number": p.page_number, "section_title": p.section_title, "version": v.version_identifier, "publication_date": v.publication_date, "effective_date": v.effective_date, "verification_status": v.verification_status, "source": {"title": s.title, "issuing_authority": s.issuing_authority, "url": s.source_url}} for _, p, v, s in ranked[:max(1, min(limit, 100))]]}

