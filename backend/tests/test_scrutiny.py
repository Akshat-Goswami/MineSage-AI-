import json
from types import SimpleNamespace
from uuid import UUID

from app.models.documents import Document, DocumentChunk, DocumentVersion
from app.models.entities import Project, User
from app.schemas.scrutiny import (
    ComplianceResult, DocumentAnalysis, Finding, RegulatoryBaseline,
    Requirement, TechnicalComparisonResult, CandidateTechnical,
)
from app.services import scrutiny as scrutiny_service
from app.services.assistant import _build_evidence
from app.services.scrutiny import candidate_is_eligible
from tests.conftest import auth, register


def test_mandatory_failure_blocks_candidate_independent_of_technical_score():
    findings = [Finding(
        requirement_id="mandatory-1", classification="non_compliant",
        severity="critical", mandatory_requirement=True, title="Missing statutory item",
        explanation="The plan lacks required evidence.",
    )]
    # Scores are deliberately outside this policy function: ranking cannot clear a violation.
    assert candidate_is_eligible(findings) is False


def test_unresolved_mandatory_requirement_blocks_candidate():
    findings = [Finding(
        requirement_id="mandatory-2", classification="insufficient_information",
        severity="high", mandatory_requirement=True, title="No evidence",
        explanation="The submitted plan does not establish this requirement.",
    )]
    assert candidate_is_eligible(findings) is False


def test_partially_satisfied_mandatory_requirement_blocks_candidate():
    findings = [Finding(
        requirement_id="mandatory-3", classification="partially_compliant",
        severity="critical", mandatory_requirement=True, title="Partial statutory evidence",
        explanation="A required part remains unsupported.",
    )]
    assert candidate_is_eligible(findings) is False


def test_non_mandatory_or_noncritical_findings_do_not_automatically_disqualify():
    findings = [Finding(
        requirement_id="technical-1", classification="partially_compliant",
        severity="medium", mandatory_requirement=False, title="Improvement area",
        explanation="A technical improvement is recommended.",
    )]
    assert candidate_is_eligible(findings) is True


def test_multi_candidate_workflow_keeps_mandatory_gate_and_citations(client, monkeypatch):
    account = register(client)
    headers = auth(client, account["access_token"])
    project = client.post("/api/v1/projects", headers=headers, json={
        "name": "Fictional limestone acceptance", "mine_name": "Test mine",
        "location": "Synthetic Rajasthan", "mineral_type": "Limestone",
    }).json()
    db = client.app.state.testing_session_factory()
    versions = []
    try:
        owner = db.query(User).filter_by(email="user@example.com").one()
        project_row = db.get(Project, UUID(project["id"]))
        for index, name in enumerate(("Plan_A_Cedar_Ridge.pdf", "Plan_B_Silver_Creek.pdf")):
            document = Document(organization_id=owner.organization_id, project_id=project_row.id,
                                owner_id=owner.id, title=name, category="mining_plan")
            db.add(document)
            db.flush()
            version = DocumentVersion(
                document_id=document.id, organization_id=owner.organization_id, version_number=1,
                original_filename=name, media_type="application/pdf", byte_size=100,
                sha256=("a" if index == 0 else "b") * 64, processing_status="completed",
                extraction_method="text", created_by=owner.id,
            )
            db.add(version)
            db.flush()
            db.add(DocumentChunk(
                document_version_id=version.id, document_id=document.id,
                organization_id=owner.organization_id, project_id=project_row.id,
                chunk_index=0, text=f"Synthetic source evidence for {name}; emergency response section "
                                    f"{'is included' if index == 0 else 'is absent'}.",
                page_start=2 + index, page_end=2 + index, section_path=["Safety"],
                source_element_ids=[], extraction_methods=["text"],
            ))
            versions.append(version.id)
        db.commit()
    finally:
        db.close()

    regulatory_id = "reg:synthetic-provision"
    provision = SimpleNamespace(id="synthetic-provision", provision_number="DEMO-MANDATORY-01",
                                section_title="Synthetic demo condition", text="Emergency response section is included.", page_number=1)
    reg_version = SimpleNamespace(version_identifier="fixture-v1", effective_date=None,
                                   verification_status="admin_reviewed")
    reg_source = SimpleNamespace(title="Synthetic test corpus — not law", issuing_authority="Demo fixture",
                                 source_url=None)
    monkeypatch.setattr(scrutiny_service, "retrieve_regulatory_passages",
                        lambda *_args, **_kwargs: [(1.0, provision, reg_version, reg_source)])

    def fake_generate(system, content, response_model):
        data = json.loads(content)
        if response_model is DocumentAnalysis:
            item = data["evidence"][0]
            return DocumentAnalysis(summary="Synthetic analysis", facts=[], evidence_ids=[item["id"]])
        if response_model is RegulatoryBaseline:
            return RegulatoryBaseline(requirements=[Requirement(
                requirement_id="DEMO-MANDATORY-01", title="Emergency response section",
                provision="Synthetic demo condition", source_id=regulatory_id,
                applicability="applicable", mandatory=True, rationale="Synthetic fixture only.",
                evidence_ids=[regulatory_id],
            )])
        if response_model is ComplianceResult:
            item = data["document_evidence"][0]
            missing = "absent" in item["excerpt"]
            return ComplianceResult(summary="Synthetic compliance result", findings=[Finding(
                requirement_id="DEMO-MANDATORY-01",
                classification="non_compliant" if missing else "compliant",
                severity="critical" if missing else "informational", mandatory_requirement=True,
                title="Emergency response section", explanation="Synthetic evidence check.",
                proposal_evidence=[] if missing else [item["id"]],
                regulatory_evidence=[regulatory_id],
            )])
        candidates = data["candidates"]
        return TechnicalComparisonResult(evaluations=[CandidateTechnical(
            candidate_id=item["candidate_id"], score=100 if "Plan_B" in item["name"] else 75,
            summary="Synthetic technical assessment", evidence_ids=[item["evidence"][0]["id"]],
        ) for item in candidates])

    monkeypatch.setattr(scrutiny_service, "generate_structured", fake_generate)
    response = client.post(f"/api/v1/projects/{project['id']}/scrutiny", headers=headers,
                           json={"version_ids": [str(item) for item in versions], "document_type": "mining_plan"})
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["status"] == "completed"
    assert result["recommendation"]["candidate_name"] == "Plan_A_Cedar_Ridge.pdf"
    by_name = {item["name"]: item for item in result["candidates"]}
    assert by_name["Plan_A_Cedar_Ridge.pdf"]["eligible"] is True
    assert by_name["Plan_B_Silver_Creek.pdf"]["score"] == 100
    assert by_name["Plan_B_Silver_Creek.pdf"]["eligible"] is False
    assert by_name["Plan_B_Silver_Creek.pdf"]["findings"][0]["classification"] == "non_compliant"
    assert by_name["Plan_A_Cedar_Ridge.pdf"]["findings"][0]["proposal_evidence"][0]["source"]["page_start"] == 2
    db = client.app.state.testing_session_factory()
    try:
        project_row = db.get(Project, UUID(project["id"]))
        citations, context, *_ = _build_evidence(db, project_row, "Why was Plan B not recommended?")
        assert any(item["id"].startswith("scrutiny:") for item in citations)
        assert any(item["id"].startswith("scrutiny-run:") for item in citations)
        assert "Plan_B_Silver_Creek.pdf" in context
    finally:
        db.close()
