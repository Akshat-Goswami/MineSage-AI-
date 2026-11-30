from app.core.security import create_access_token, hash_password, verify_password
from app.models.entities import Project, User
from app.models.entities import AuditLog, ProjectMember
from sqlalchemy import select
from uuid import UUID
from datetime import datetime, timedelta, timezone
import jwt
from fastapi import Response
from app.main import app
from app.core.config import get_settings, Settings
from app.api import auth as auth_api
from scripts.set_user_role import set_user_role
from .conftest import auth, register


def test_password_hashing():
    hashed = hash_password("very-secure-pass-123")
    assert hashed != "very-secure-pass-123"
    assert verify_password("very-secure-pass-123", hashed)
    assert not verify_password("wrong", hashed)


def test_signing_key_rejects_placeholder_and_short_values():
    import pytest
    with pytest.raises(ValueError):
        Settings(secret_key="short")
    with pytest.raises(ValueError):
        Settings(secret_key="replace-with-at-least-32-random-bytes")


def test_registration_login_me_refresh_logout(client):
    created = register(client)
    assert created["user"]["role"] == "mining_company"
    assert client.cookies.get("minesage_refresh")
    assert client.get("/api/v1/auth/me", headers=auth(client, created["access_token"])).status_code == 200
    login = client.post("/api/v1/auth/login", json={"email":"user@example.com","password":"very-secure-pass-123"})
    assert login.status_code == 200
    pre_rotation_cookie = client.cookies.get("minesage_refresh")
    refreshed = client.post("/api/v1/auth/refresh")
    assert refreshed.status_code == 200
    assert refreshed.json()["access_token"] != created["access_token"]
    rotated_cookie = client.cookies.get("minesage_refresh")
    client.cookies.set("minesage_refresh", pre_rotation_cookie, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").status_code == 401
    client.cookies.set("minesage_refresh", rotated_cookie, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").status_code == 401
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_refresh_cookie_is_http_only_scoped_and_secure_when_configured(client, monkeypatch):
    result = register(client)
    db = app.state.testing_session_factory()
    try:
        user = db.scalar(select(User).where(User.email == "user@example.com"))
        safe = Settings(secret_key=get_settings().secret_key, cookie_secure=True)
        monkeypatch.setattr(auth_api, "get_settings", lambda: safe)
        response = Response()
        auth_api.issue_refresh(db, user, response)
        cookie = response.headers["set-cookie"].lower()
        assert "httponly" in cookie
        assert "secure" in cookie
        assert "samesite=lax" in cookie
        assert "path=/api/v1/auth" in cookie
    finally:
        db.close()


def test_invalid_login_and_unauthorized(client):
    assert client.post("/api/v1/auth/login", json={"email":"missing@example.com","password":"no"}).status_code == 401
    assert client.get("/api/v1/projects").status_code == 401
    assert client.get("/api/v1/projects", headers={"Authorization":"Bearer malformed"}).status_code == 401
    registered = register(client)
    expired = jwt.encode({"sub":registered["user"]["id"],"type":"access","iat":datetime.now(timezone.utc)-timedelta(minutes=5),"exp":datetime.now(timezone.utc)-timedelta(seconds=1)},get_settings().secret_key,algorithm="HS256")
    assert client.get("/api/v1/auth/me", headers=auth(client, expired)).status_code == 401
    forged_role = jwt.encode({"sub":registered["user"]["id"],"role":"admin","type":"access","iat":datetime.now(timezone.utc),"exp":datetime.now(timezone.utc)+timedelta(minutes=5)},get_settings().secret_key,algorithm="HS256")
    assert client.get("/api/v1/auth/me", headers=auth(client, forged_role)).json()["role"] == "mining_company"
    header, payload, signature = registered["access_token"].split(".")
    signature = ("a" if signature[0] != "a" else "b") + signature[1:]
    tampered = f"{header}.{payload}.{signature}"
    assert client.get("/api/v1/auth/me", headers=auth(client, tampered)).status_code == 401


def test_role_permissions_and_project_crud(client):
    result = register(client)
    headers = auth(client, result["access_token"])
    data = {"name":"North Block","mine_name":"North Mine","location":"Rajasthan","mineral_type":"Zinc","description":"Exploration phase","organization_id":"00000000-0000-0000-0000-000000000001","owner_id":"00000000-0000-0000-0000-000000000002"}
    created = client.post("/api/v1/projects", json=data, headers=headers)
    assert created.status_code == 201
    project_id = created.json()["id"]
    assert created.json()["organization_id"] == result["user"]["organization_id"]
    assert client.get("/api/v1/projects", headers=headers).json()[0]["id"] == project_id
    assert client.get(f"/api/v1/projects/{project_id}", headers=headers).status_code == 200
    updated = client.patch(f"/api/v1/projects/{project_id}", json={"name":"North Block Revised"}, headers=headers)
    assert updated.json()["name"] == "North Block Revised"
    assert client.patch(f"/api/v1/projects/{project_id}", json={"name":None}, headers=headers).status_code == 422
    assert client.patch(f"/api/v1/projects/{project_id}", json={"description":None}, headers=headers).status_code == 200
    assert client.post(f"/api/v1/projects/{project_id}/archive", headers=headers).json()["status"] == "archived"
    assert client.get("/api/v1/projects", headers=headers).json() == []
    assert client.delete(f"/api/v1/projects/{project_id}", headers=headers).status_code == 403


def test_admin_role_can_delete_project(client):
    result = register(client)
    db = app.state.testing_session_factory()
    try:
        user = db.scalar(select(User).where(User.email == "user@example.com"))
        user.role = "admin"
        db.commit()
    finally:
        db.close()
    headers = auth(client, result["access_token"])
    created = client.post("/api/v1/projects", json={"name":"Mine A","mine_name":"Mine","location":"State","mineral_type":"Iron"}, headers=headers)
    assert created.status_code == 201
    assert client.delete(f"/api/v1/projects/{created.json()['id']}", headers=headers).status_code == 204
    db = app.state.testing_session_factory()
    try:
        assert db.query(AuditLog).filter(AuditLog.action == "project.deleted").count() == 1
    finally:
        db.close()


def test_technical_reviewer_can_update_but_not_delete(client):
    owner = register(client)
    project = client.post("/api/v1/projects", json={"name":"Mine A","mine_name":"Mine","location":"State","mineral_type":"Iron"}, headers=auth(client, owner["access_token"])).json()
    db = app.state.testing_session_factory()
    try:
        reviewer = User(organization_id=UUID(project["organization_id"]), email="reviewer@example.com", full_name="Reviewer", password_hash=hash_password("very-secure-pass-123"), role="technical_reviewer")
        db.add(reviewer)
        db.commit()
        token = create_access_token(str(reviewer.id), reviewer.role)
    finally:
        db.close()
    headers = auth(client, token)
    assert client.patch(f"/api/v1/projects/{project['id']}", json={"description":"Reviewer note"}, headers=headers).status_code == 200
    assert client.delete(f"/api/v1/projects/{project['id']}", headers=headers).status_code == 403


def test_organization_isolation_and_dashboard(client):
    a = register(client, "a@example.com", "Org A")
    b = register(client, "b@example.com", "Org B")
    data = {"name":"Mine A","mine_name":"A","location":"State","mineral_type":"Iron"}
    project = client.post("/api/v1/projects", json=data, headers=auth(client, a["access_token"])).json()
    bh = auth(client, b["access_token"])
    assert client.get(f"/api/v1/projects/{project['id']}", headers=bh).status_code == 404
    assert client.get("/api/v1/projects", headers=bh).json() == []
    assert client.patch(f"/api/v1/projects/{project['id']}", json={"name":"Hijacked"}, headers=bh).status_code == 404
    assert client.post(f"/api/v1/projects/{project['id']}/archive", headers=bh).status_code == 404
    stats = client.get("/api/v1/dashboard/stats", headers=bh).json()
    assert stats["total_projects"] == 0
    assert stats["total_documents"] == 0
    ah = auth(client, a["access_token"])
    assert client.get("/api/v1/dashboard/stats", headers=ah).json()["total_projects"] == 1


def test_cross_organization_membership_does_not_grant_project_access(client):
    a = register(client, "member-owner@example.com", "Org A")
    b = register(client, "member-other@example.com", "Org B")
    project = client.post("/api/v1/projects", json={"name":"Mine A","mine_name":"Mine","location":"State","mineral_type":"Iron"}, headers=auth(client, a["access_token"])).json()
    db = app.state.testing_session_factory()
    try:
        # The schema-level tenant FK rejects a cross-organization membership.
        from sqlalchemy.exc import IntegrityError
        db.add(ProjectMember(project_id=UUID(project["id"]), user_id=UUID(b["user"]["id"]), organization_id=UUID(a["user"]["organization_id"]), role="viewer"))
        try:
            db.commit()
            assert False, "cross-organization membership must be rejected"
        except IntegrityError:
            db.rollback()
    finally:
        db.close()
    headers = auth(client, b["access_token"])
    assert client.get(f"/api/v1/projects/{project['id']}", headers=headers).status_code == 404
    assert client.get("/api/v1/projects", headers=headers).json() == []


def test_org_admin_is_not_platform_admin_and_platform_grant_is_explicit(client):
    owner = register(client, "owner-scope@example.com", "Org A")
    outsider_admin = register(client, "admin-scope@example.com", "Org B")
    db = app.state.testing_session_factory()
    try:
        db.get(User, UUID(outsider_admin["user"]["id"])).role = "admin"
        db.commit()
    finally:
        db.close()
    project = client.post("/api/v1/projects", headers=auth(client, owner["access_token"]), json={"name":"Mine A","mine_name":"Pit","location":"State","mineral_type":"Iron"}).json()
    admin_headers = auth(client, outsider_admin["access_token"])
    assert client.get(f"/api/v1/projects/{project['id']}", headers=admin_headers).status_code == 404
    assert client.patch(f"/api/v1/projects/{project['id']}", headers=admin_headers, json={"name":"Changed"}).status_code == 404
    db = app.state.testing_session_factory()
    try:
        from app.models.entities import PlatformAdministrator
        db.add(PlatformAdministrator(user_id=UUID(outsider_admin["user"]["id"]), assigned_by="security-test"))
        db.commit()
    finally:
        db.close()
    assert client.get(f"/api/v1/projects/{project['id']}", headers=admin_headers).status_code == 200


def test_project_membership_read_and_write_roles(client):
    owner = register(client, "owner-member@example.com", "Member Org")
    project = client.post("/api/v1/projects", headers=auth(client, owner["access_token"]), json={"name":"Member Mine","mine_name":"Pit","location":"State","mineral_type":"Iron"}).json()
    db = app.state.testing_session_factory()
    try:
        accounts = []
        for email, role in (("viewer-member@example.com", "viewer"), ("editor-member@example.com", "editor")):
            account = User(organization_id=UUID(owner["user"]["organization_id"]), email=email, full_name="Org Member", password_hash=hash_password("very-secure-pass-123"), role="mining_company")
            db.add(account)
            db.flush()
            db.add(ProjectMember(project_id=UUID(project["id"]), user_id=account.id, organization_id=UUID(owner["user"]["organization_id"]), role=role))
            accounts.append((account.id, create_access_token(str(account.id), account.role)))
        db.commit()
    finally:
        db.close()
    viewer_headers = auth(client, accounts[0][1])
    editor_headers = auth(client, accounts[1][1])
    assert client.get(f"/api/v1/projects/{project['id']}", headers=viewer_headers).status_code == 200
    assert client.patch(f"/api/v1/projects/{project['id']}", headers=viewer_headers, json={"name":"No"}).status_code == 403
    assert client.patch(f"/api/v1/projects/{project['id']}", headers=editor_headers, json={"name":"Updated by editor"}).status_code == 200


def test_auth_and_project_actions_write_audit_records(client):
    registered = register(client, "audited@example.com", "Audit Org")
    login = client.post("/api/v1/auth/login", json={"email":"audited@example.com","password":"very-secure-pass-123"})
    old_cookie = client.cookies.get("minesage_refresh")
    refreshed = client.post("/api/v1/auth/refresh")
    current_cookie = client.cookies.get("minesage_refresh")
    client.cookies.set("minesage_refresh", old_cookie, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").status_code == 401
    client.cookies.set("minesage_refresh", current_cookie, path="/api/v1/auth")
    new_login = client.post("/api/v1/auth/login", json={"email":"audited@example.com","password":"very-secure-pass-123"})
    assert new_login.status_code == 200
    headers = auth(client, refreshed.json()["access_token"])
    project = client.post("/api/v1/projects", json={"name":"Audited Mine","mine_name":"Mine","location":"State","mineral_type":"Iron"}, headers=headers).json()
    assert client.patch(f"/api/v1/projects/{project['id']}", json={"description":"Updated"}, headers=headers).status_code == 200
    assert client.post(f"/api/v1/projects/{project['id']}/archive", headers=headers).status_code == 200
    new_refresh_cookie = new_login.headers["set-cookie"].split(";",1)[0]
    client.post("/api/v1/auth/logout", headers={"Cookie":new_refresh_cookie})
    db = app.state.testing_session_factory()
    try:
        rows = db.query(AuditLog).filter(AuditLog.organization_id == UUID(registered["user"]["organization_id"])).all()
        actions = {row.action for row in rows}
        assert {"user.registered","auth.login","auth.refresh","auth.refresh_reuse_detected","auth.logout","project.created","project.updated","project.archived"} <= actions
        assert all(row.details is None for row in rows)
    finally:
        db.close()


def test_registration_does_not_allow_role_escalation(client):
    response = client.post("/api/v1/auth/register", json={"email":"role@example.com","full_name":"Test User","password":"very-secure-pass-123","organization_name":"Org","role":"admin"})
    assert response.status_code == 201
    assert response.json()["user"]["role"] == "mining_company"


def test_operator_role_change_is_audited(client):
    result = register(client, "operator-target@example.com", "Operator Org")
    db = app.state.testing_session_factory()
    try:
        user = set_user_role(db, result["user"]["email"], "technical_reviewer")
        assert user.role == "technical_reviewer"
        event = db.query(AuditLog).filter(AuditLog.action == "user.role_changed").one()
        assert event.actor_id is None
        assert event.resource_id == str(user.id)
        assert '"to": "technical_reviewer"' in event.details
    finally:
        db.close()
