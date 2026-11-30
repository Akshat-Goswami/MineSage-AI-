"""Operator-only role provisioning: python -m scripts.set_user_role email role."""
import sys
import json

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.entities import AuditLog, User

ROLES = {"mining_company", "technical_reviewer", "admin"}

def set_user_role(db, email: str, role: str):
    if role not in ROLES:
        raise ValueError("Unsupported role")
    user = db.scalar(select(User).where(User.email == email.lower()))
    if not user:
        raise LookupError("No user found with that email")
    old_role = user.role
    user.role = role
    db.add(AuditLog(organization_id=user.organization_id, actor_id=None, action="user.role_changed", resource_type="user", resource_id=str(user.id), details=json.dumps({"from": old_role, "to": role})))
    db.commit()
    return user

def main():
    if len(sys.argv) != 3 or sys.argv[2] not in ROLES:
        raise SystemExit("Usage: python -m scripts.set_user_role <email> <mining_company|technical_reviewer|admin>")
    db = SessionLocal()
    try:
        user = set_user_role(db, sys.argv[1], sys.argv[2])
        print(f"Updated {user.email} to role {user.role}")
    finally:
        db.close()

if __name__ == "__main__":
    main()
