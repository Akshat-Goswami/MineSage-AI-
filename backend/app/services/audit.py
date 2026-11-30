import json
from sqlalchemy.orm import Session
from app.models.entities import AuditLog, User


def record(db: Session, user: User, action: str, resource_type: str, resource_id: str | None, details: dict | None = None, *, organization_id=None):
    db.add(AuditLog(organization_id=organization_id or user.organization_id, actor_id=user.id, action=action, resource_type=resource_type, resource_id=resource_id, details=json.dumps(details) if details else None))
