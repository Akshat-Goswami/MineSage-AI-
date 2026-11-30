"""Explicit operator-only grant/revoke for platform-wide administration."""
import argparse

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.entities import AuditLog, PlatformAdministrator, User


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("email")
    parser.add_argument("action", choices=("grant", "revoke"))
    parser.add_argument("--operator", required=True, help="Operator identity/ticket reference for audit")
    args = parser.parse_args()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == args.email.lower()))
        if not user:
            parser.error("User not found")
        existing = db.get(PlatformAdministrator, user.id)
        if args.action == "grant" and existing is None:
            db.add(PlatformAdministrator(user_id=user.id, assigned_by=args.operator))
        elif args.action == "revoke" and existing is not None:
            db.delete(existing)
        db.add(AuditLog(organization_id=user.organization_id, actor_id=None, action=f"platform_admin.{args.action}", resource_type="user", resource_id=str(user.id), details=f"operator={args.operator}"))
        db.commit()


if __name__ == "__main__":
    main()
