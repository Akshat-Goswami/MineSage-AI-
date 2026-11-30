import io
from uuid import UUID

import fitz
from docx import Document as DocxDocument

from app.services.document_processing import chunks, extract, local_embedding
from app.services import document_storage
from app.services.document_storage import persist_upload
from app.tasks import process_document
from tests.conftest import auth, register


def pdf_bytes(text="Mining plan evidence for closure and water management."):
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    return document.tobytes()


def docx_bytes():
    document = DocxDocument()
    document.add_heading("Closure plan", level=1)
    document.add_paragraph("Progressive reclamation will restore disturbed areas.")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Year"
    table.cell(0, 1).text = "Area"
    table.cell(1, 0).text = "2027"
    table.cell(1, 1).text = "12 ha"
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def test_pdf_docx_extraction_preserves_page_and_table_provenance():
    pdf_pages = extract(pdf_bytes(), "application/pdf")
    assert len(pdf_pages) == 1
    assert pdf_pages[0].number == 1
    assert "water management" in pdf_pages[0].text
    pdf_chunks = chunks([(p.number, p.method, p.text, p.elements) for p in pdf_pages])
    assert pdf_chunks[0]["page_start"] == pdf_chunks[0]["page_end"] == 1
    assert "pymupdf" in pdf_chunks[0]["extraction_methods"]

    docx_pages = extract(docx_bytes(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    assert len(docx_pages) == 1
    assert any(element["kind"] == "table" for element in docx_pages[0].elements)
    docx_chunks = chunks([(p.number, p.method, p.text, p.elements) for p in docx_pages])
    assert docx_chunks[0]["section_path"] == ["Closure plan"]
    table_chunks = [piece for piece in docx_chunks if piece.get("_table_element")]
    assert len(table_chunks) == 1
    assert "2027 | 12 ha" in table_chunks[0]["text"]
    assert "12 ha" in docx_pages[0].text
    vector = local_embedding("mine closure water", 384)
    assert len(vector) == 384
    assert abs(sum(value * value for value in vector) - 1.0) < 1e-6


def test_private_s3_storage_adapter_put_get_delete(monkeypatch):
    from app.core.config import get_settings
    settings = get_settings()
    monkeypatch.setattr(settings, "storage_backend", "s3")
    monkeypatch.setattr(settings, "s3_endpoint_url", "https://objects.example.test")
    monkeypatch.setattr(settings, "s3_bucket", "private-test-bucket")
    monkeypatch.setattr(settings, "s3_access_key_id", "fake-access")
    monkeypatch.setattr(settings, "s3_secret_access_key", "fake-secret")

    class MemoryS3:
        def __init__(self): self.objects = {}; self.calls = []
        def put_object(self, **kwargs):
            self.calls.append(("put", kwargs["Bucket"], kwargs["Key"]))
            self.objects[(kwargs["Bucket"], kwargs["Key"])] = kwargs["Body"]
        def get_object(self, **kwargs):
            self.calls.append(("get", kwargs["Bucket"], kwargs["Key"]))
            return {"Body": io.BytesIO(self.objects[(kwargs["Bucket"], kwargs["Key"])])}
        def delete_object(self, **kwargs):
            self.calls.append(("delete", kwargs["Bucket"], kwargs["Key"]))
            self.objects.pop((kwargs["Bucket"], kwargs["Key"]), None)

    fake = MemoryS3()
    monkeypatch.setattr(document_storage, "_create_s3_client", lambda _settings: fake)
    storage = document_storage.get_storage()
    storage.put("a1b2c3", b"private pdf bytes")
    assert storage.get("a1b2c3") == b"private pdf bytes"
    storage.delete("a1b2c3")
    assert fake.calls == [("put", "private-test-bucket", "a1b2c3"), ("get", "private-test-bucket", "a1b2c3"), ("delete", "private-test-bucket", "a1b2c3")]


def test_ocr_adapter_provenance_is_preserved(monkeypatch):
    from app.core.config import get_settings
    from app.services.ocr import OCRResult
    settings = get_settings()
    monkeypatch.setattr(settings, "ocr_enabled", True)

    class FixtureOCR:
        def extract_pdf_page(self, page):
            return OCRResult("TEST OCR text", 87.5, 2)

    pdf = fitz.open()
    pdf.new_page()
    pages = extract(pdf.tobytes(), "application/pdf", FixtureOCR())
    assert pages[0].method == "pymupdf_ocr"
    assert pages[0].text == "TEST OCR text"
    assert pages[0].metadata["ocr_confidence_mean"] == 87.5
    assert pages[0].metadata["ocr_confidence_sample_count"] == 2


def test_upload_rejects_mismatched_and_unsupported_file_types(tmp_path, monkeypatch):
    from app.core.config import get_settings
    settings = get_settings()
    monkeypatch.setattr(settings, "storage_root", str(tmp_path))
    from fastapi import HTTPException
    try:
        persist_upload("report.pdf", b"not pdf")
        assert False, "expected rejected file"
    except HTTPException as exc:
        assert exc.status_code == 415
    try:
        persist_upload("malware.exe", b"MZ" + b"0" * 20)
        assert False, "expected rejected extension"
    except HTTPException as exc:
        assert exc.status_code == 415


def test_upload_listing_and_cross_organization_document_isolation(client, monkeypatch, tmp_path):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "storage_root", str(tmp_path))
    monkeypatch.setattr(process_document, "delay", lambda job_id: None)
    user = register(client, "docs-owner@example.com", "Docs Org")
    created = client.post("/api/v1/projects", headers=auth(client, user["access_token"]), json={"name":"Mine","mine_name":"Pit","location":"Region","mineral_type":"Coal"})
    assert created.status_code == 201
    project_id = created.json()["id"]
    uploaded = client.post(f"/api/v1/projects/{project_id}/documents", headers=auth(client, user["access_token"]), data={"title":"Mining Plan","category":"mining_plan"}, files={"file":("plan.pdf", pdf_bytes(), "application/pdf")})
    assert uploaded.status_code == 202, uploaded.text
    body = uploaded.json()
    assert body["version"]["processing_status"] == "queued"
    assert body["job_status"] == "queued"
    listed = client.get(f"/api/v1/projects/{project_id}/documents", headers=auth(client, user["access_token"]))
    assert listed.status_code == 200
    assert listed.json()[0]["title"] == "Mining Plan"
    assert client.get("/api/v1/dashboard/stats", headers=auth(client, user["access_token"])).json()["total_documents"] == 1

    outsider = register(client, "docs-outsider@example.com", "Other Org")
    denied = client.get(f"/api/v1/documents/{body['document_id']}", headers=auth(client, outsider["access_token"]))
    assert denied.status_code == 404
    cross_list = client.get(f"/api/v1/projects/{project_id}/documents", headers=auth(client, outsider["access_token"]))
    assert cross_list.status_code == 404
    outside_headers = auth(client, outsider["access_token"])
    assert client.get(f"/api/v1/documents/{body['document_id']}/versions/{body['version']['id']}/pages", headers=outside_headers).status_code == 404
    assert client.get(f"/api/v1/documents/{body['document_id']}/versions/{body['version']['id']}/status", headers=outside_headers).status_code == 404
    assert client.get(f"/api/v1/projects/{project_id}/documents/search", headers=outside_headers, params={"q":"water"}).status_code == 404
    assert client.get("/api/v1/dashboard/stats", headers=auth(client, outsider["access_token"])).json()["total_documents"] == 0

    # Run the real Celery task body against the endpoint fixture's isolated database.
    import app.tasks as task_module
    monkeypatch.setattr(task_module, "SessionLocal", client.app.state.testing_session_factory)
    result = process_document.apply(args=[str(body["job_id"])], task_id="test-document-task")
    assert result.successful(), str(result.result)
    duplicate = process_document.apply(args=[str(body["job_id"])], task_id="different-duplicate-task")
    assert duplicate.successful()
    verify_db = client.app.state.testing_session_factory()
    try:
        from app.models.documents import DocumentChunk, DocumentChunkElement, DocumentVersion, Embedding, ExtractedPage
        from app.models.entities import AuditLog
        version = verify_db.get(DocumentVersion, UUID(body["version"]["id"]))
        assert version.processing_status == "completed"
        assert verify_db.query(ExtractedPage).filter_by(document_version_id=version.id).count() == 1
        assert verify_db.query(DocumentChunk).filter_by(document_version_id=version.id).count() == 1
        assert verify_db.query(DocumentChunkElement).count() >= 1
        assert verify_db.query(Embedding).join(DocumentChunk).filter(DocumentChunk.document_version_id == version.id).count() == 1
        assert verify_db.query(AuditLog).filter_by(action="document.uploaded").count() == 1
        assert verify_db.query(AuditLog).filter_by(action="document.processing_completed").count() == 1
    finally:
        verify_db.close()


def test_inline_dispatch_processes_upload_without_a_broker(client, monkeypatch, tmp_path):
    from app.core.config import get_settings
    settings = get_settings()
    monkeypatch.setattr(settings, "storage_root", str(tmp_path))
    monkeypatch.setattr(settings, "task_dispatch_mode", "inline")
    user = register(client, "inline-worker@example.com", "Inline Worker Test Org")
    headers = auth(client, user["access_token"])
    project = client.post("/api/v1/projects", headers=headers, json={"name":"Inline Test","mine_name":"Test Pit","location":"Test","mineral_type":"Limestone"}).json()
    import app.tasks as task_module
    monkeypatch.setattr(task_module, "SessionLocal", client.app.state.testing_session_factory)
    uploaded = client.post(f"/api/v1/projects/{project['id']}/documents", headers=headers, data={"title":"Inline plan"}, files={"file":("plan.pdf", pdf_bytes(), "application/pdf")})
    assert uploaded.status_code == 202
    body = uploaded.json()
    status = client.get(f"/api/v1/documents/{body['document_id']}/versions/{body['version']['id']}/status", headers=headers)
    assert status.status_code == 200
    assert status.json()["processing_status"] == "completed"


def test_regulatory_source_requires_admin_approval_before_search(client):
    from app.models.entities import PlatformAdministrator, User
    user = register(client, "regulatory-admin@example.com", "Regulatory Test Org")
    db = client.app.state.testing_session_factory()
    try:
        account = db.get(User, UUID(user["user"]["id"]))
        account.role = "admin"
        db.add(PlatformAdministrator(user_id=account.id, assigned_by="test-fixture"))
        db.commit()
    finally:
        db.close()
    headers = auth(client, user["access_token"])
    payload = {"title":"TEST FIXTURE ONLY — sample source", "issuing_authority":"Test authority", "source_url":"https://example.invalid/test-source", "version_identifier":"fixture-v1", "provisions":[{"number":"TEST-1", "text":"TEST FIXTURE ONLY: a mining plan must describe water monitoring."}]}
    created = client.post("/api/v1/admin/regulatory-sources", headers=headers, json=payload)
    assert created.status_code == 201, created.text
    assert created.json()["verification_status"] == "unverified"
    query = client.get("/api/v1/regulatory/provisions/search", headers=headers, params={"q":"water monitoring"})
    assert query.status_code == 200
    assert query.json()["results"] == []
    approved = client.post(f"/api/v1/admin/regulatory-sources/{created.json()['version_id']}/approve", headers=headers, json={"comments":"TEST FIXTURE ONLY; admin approval-path test."})
    assert approved.status_code == 200
    assert approved.json()["verification_status"] == "admin_reviewed"
    query = client.get("/api/v1/regulatory/provisions/search", headers=headers, params={"q":"water monitoring"})
    assert query.status_code == 200
    assert query.json()["results"][0]["provision_number"] == "TEST-1"
    assert query.json()["authoritative"] is False
    assert query.json()["results"][0]["verification_status"] == "admin_reviewed"


def test_organization_admin_cannot_manage_global_regulatory_sources(client):
    user = register(client, "org-reg-admin@example.com", "Regulatory Org")
    db = client.app.state.testing_session_factory()
    try:
        from app.models.entities import User
        db.get(User, UUID(user["user"]["id"])).role = "admin"
        db.commit()
    finally:
        db.close()
    response = client.post("/api/v1/admin/regulatory-sources", headers=auth(client, user["access_token"]), json={
        "title":"Test regulation", "issuing_authority":"Authority", "source_url":"https://example.invalid/law",
        "version_identifier":"v1", "provisions":[{"number":"1", "text":"A provision."}],
    })
    assert response.status_code == 403


def test_project_member_isolation_and_version_id_binding(client, monkeypatch, tmp_path):
    from app.core.config import get_settings
    from app.models.entities import ProjectMember
    monkeypatch.setattr(get_settings(), "storage_root", str(tmp_path))
    monkeypatch.setattr(process_document, "delay", lambda job_id: None)
    owner = register(client, "evidence-owner@example.com", "Evidence Org")
    other = register(client, "evidence-other@example.com", "Other Evidence Org")
    owner_h = auth(client, owner["access_token"])
    project = client.post("/api/v1/projects", headers=owner_h, json={"name":"Evidence Mine","mine_name":"Pit","location":"State","mineral_type":"Coal"}).json()
    upload = client.post(f"/api/v1/projects/{project['id']}/documents", headers=owner_h, data={"title":"Mine Plan"}, files={"file":("plan.pdf", pdf_bytes(), "application/pdf")})
    assert upload.status_code == 202
    outsider_project = client.post("/api/v1/projects", headers=auth(client, other["access_token"]), json={"name":"Other Mine","mine_name":"Pit","location":"State","mineral_type":"Coal"}).json()
    other_upload = client.post(f"/api/v1/projects/{outsider_project['id']}/documents", headers=auth(client, other["access_token"]), data={"title":"Other Plan"}, files={"file":("other.pdf", pdf_bytes("secret other tenant"), "application/pdf")})
    db = client.app.state.testing_session_factory()
    try:
        from app.core.security import create_access_token, hash_password
        from app.models.entities import User
        member_user = User(organization_id=UUID(owner["user"]["organization_id"]), email="evidence-member@example.com", full_name="Project Member", password_hash=hash_password("very-secure-pass-123"), role="mining_company")
        db.add(member_user)
        db.flush()
        member_token = create_access_token(str(member_user.id), member_user.role)
        db.add(ProjectMember(project_id=UUID(project["id"]), user_id=member_user.id, organization_id=UUID(owner["user"]["organization_id"]), role="viewer"))
        db.commit()
    finally:
        db.close()
    member_h = auth(client, member_token)
    assert client.get(f"/api/v1/projects/{project['id']}/documents", headers=member_h).status_code == 200
    assert client.post(f"/api/v1/projects/{project['id']}/documents", headers=member_h, data={"title":"No upload"}, files={"file":("x.pdf", pdf_bytes(), "application/pdf")}).status_code == 403
    assert client.get(f"/api/v1/documents/{upload.json()['document_id']}/versions/{other_upload.json()['version']['id']}/pages", headers=member_h).status_code == 404
    assert client.get(f"/api/v1/documents/{other_upload.json()['document_id']}", headers=member_h).status_code == 404
    filtered_search = client.get(f"/api/v1/projects/{project['id']}/documents/search", headers=member_h, params={"q":"secret", "document_id":other_upload.json()["document_id"], "version_id":other_upload.json()["version"]["id"]})
    assert filtered_search.status_code == 200
    assert filtered_search.json()["results"] == []


def test_embedding_failure_keeps_partial_text_lexically_searchable(client, monkeypatch, tmp_path):
    from app.core.config import get_settings
    import app.tasks as task_module
    monkeypatch.setattr(get_settings(), "storage_root", str(tmp_path))
    monkeypatch.setattr(process_document, "delay", lambda job_id: None)
    user = register(client, "partial-doc@example.com", "Partial Org")
    token = auth(client, user["access_token"])
    project = client.post("/api/v1/projects", headers=token, json={"name":"Mine","mine_name":"Pit","location":"Region","mineral_type":"Coal"}).json()
    uploaded = client.post(f"/api/v1/projects/{project['id']}/documents", headers=token, data={"title":"Text evidence"}, files={"file":("evidence.pdf", pdf_bytes("Mine water monitoring will protect local aquifers."), "application/pdf")})
    assert uploaded.status_code == 202
    monkeypatch.setattr(task_module, "SessionLocal", client.app.state.testing_session_factory)
    monkeypatch.setattr(task_module, "embed", lambda texts: (_ for _ in ()).throw(RuntimeError("provider unavailable")))
    result = process_document.apply(args=[str(uploaded.json()["job_id"])], task_id="partial-evidence-task")
    assert not result.successful()
    db = client.app.state.testing_session_factory()
    try:
        from app.models.documents import DocumentChunk, DocumentVersion
        version = db.get(DocumentVersion, UUID(uploaded.json()["version"]["id"]))
        assert version.processing_status == "partially_processed"
        assert db.query(DocumentChunk).filter_by(document_version_id=version.id).count() == 1
    finally:
        db.close()
    found = client.get(f"/api/v1/projects/{project['id']}/documents/search", headers=token, params={"q":"water monitoring"})
    assert found.status_code == 200
    assert found.json()["results"][0]["page_start"] == 1

