"""Bounded coordinated scrutiny workflow. All provider outputs are typed and evidence-scoped."""
import json
from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.documents import (
    Document, DocumentChunk, DocumentElement, DocumentVersion, ScrutinyCandidate, ScrutinyFinding,
    ScrutinyRun,
)
from app.models.entities import Project, User
from app.schemas.scrutiny import (
    ComplianceResult, DocumentAnalysis, Finding as FindingSchema, RegulatoryBaseline,
    TechnicalComparisonResult,
)
from app.services.audit import record
from app.services.llm_provider import LLMProviderError, generate_structured
from app.services.retrieval import retrieve_regulatory_passages


DOC_SYSTEM = """You are the Document Analysis Agent. Analyze only the supplied extracted evidence for one mining or mine-closure plan. Extract technical facts, tables and values, identify missing sections and internal inconsistencies. Never infer a fact without labeling uncertainty. Every fact must cite supplied evidence IDs. Return only the required JSON schema."""
REG_SYSTEM = """You are the Regulatory Research Agent. Use only the supplied regulatory corpus entries. Establish a conservative applicable baseline based on project/document facts. Manually reviewed entries are not independently verified or authoritative. Never invent law, clause numbers, URLs or applicability. If the corpus has no suitable entry, state the limitation and do not fabricate a requirement. source_id and evidence_ids must use the supplied regulatory evidence IDs exactly. Return only the required JSON schema."""
COMP_SYSTEM = """You are the Compliance Scrutiny Agent. Compare this candidate's supplied document facts against the common regulatory baseline and systematically classify each applicable requirement. Missing evidence is insufficient_information, never compliant. Mandatory violations remain hard failures. Cite only supplied evidence IDs. Return only the required JSON schema."""
TECH_SYSTEM = """You are the Technical Evaluation and Recommendation Agent. Compare candidates on technical and operational suitability using only supplied candidate analyses and compliance results. Do not override mandatory legal failures. Score transparently from 0 to 100, identifying strengths, weaknesses and risks. Cite actual supplied document evidence IDs for each candidate; never cite another candidate's evidence. Recommend no plan if none is eligible. Return only the required JSON schema."""


def _evidence_for_version(db: Session, project: Project, version: DocumentVersion):
    rows = db.execute(
        select(DocumentChunk, Document)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(DocumentChunk.project_id == project.id,
               DocumentChunk.organization_id == project.organization_id,
               DocumentChunk.document_version_id == version.id,
               Document.status == "active")
        .order_by(DocumentChunk.page_start, DocumentChunk.id)
    ).all()
    element_ids = set()
    for chunk, _document in rows:
        for raw_id in chunk.source_element_ids or []:
            try:
                element_ids.add(UUID(str(raw_id)))
            except ValueError:
                continue
    table_map = {}
    if element_ids:
        elements = db.scalars(select(DocumentElement).where(
            DocumentElement.id.in_(element_ids), DocumentElement.table_data.is_not(None),
        )).all()
        table_map = {str(element.id): element.table_data for element in elements if element.table_data}
    evidence = []
    for chunk, document in rows:
        excerpt = chunk.text.strip()[:3000]
        if excerpt:
            evidence.append({
                "id": str(chunk.id), "document_id": str(document.id),
                "version_id": str(version.id), "document_name": version.original_filename,
                "version_number": version.version_number,
                "page_start": chunk.page_start, "page_end": chunk.page_end,
                "section": chunk.section_path or [], "excerpt": excerpt,
                "tables": [table_map[element_id] for element_id in map(str, chunk.source_element_ids or [])
                           if element_id in table_map][:8],
            })
    return evidence


def _validate_ids(ids: list[str], allowed: set[str], role: str):
    if any(item not in allowed for item in ids):
        raise LLMProviderError("invalid_citations", f"The {role} returned evidence outside its authorized bundle.")


def _dump(model):
    return model.model_dump(mode="json")


def candidate_is_eligible(findings) -> bool:
    """Hard gate: a mandatory failure or unresolved mandatory item blocks ranking."""
    return not any(
        finding.mandatory_requirement
        and finding.classification in {"non_compliant", "partially_compliant", "insufficient_information"}
        for finding in findings
    )


def execute_scrutiny(db: Session, user: User, project: Project, versions: list[DocumentVersion], document_type: str):
    run = ScrutinyRun(
        organization_id=project.organization_id, project_id=project.id, created_by=user.id,
        document_type=document_type, selected_version_ids=[str(v.id) for v in versions],
        status="running", regulatory_state="pending", started_at=datetime.now(timezone.utc),
    )
    db.add(run)
    db.flush()
    run_id = run.id
    db.commit()
    candidates = []
    analyses = []
    allowed_by_candidate = {}
    try:
        for version in versions:
            doc = db.get(Document, version.document_id)
            evidence = _evidence_for_version(db, project, version)
            if not evidence:
                raise HTTPException(422, f"Document version {version.id} has no processed evidence")
            allowed = {item["id"] for item in evidence}
            allowed_by_candidate[str(version.id)] = allowed
            analysis = generate_structured(
                DOC_SYSTEM, json.dumps({"document_type": document_type, "candidate": version.original_filename,
                                        "evidence": evidence}, ensure_ascii=False), DocumentAnalysis,
            )
            _validate_ids(analysis.evidence_ids, allowed, "Document Analysis Agent")
            for fact in analysis.facts:
                _validate_ids([ref.evidence_id for ref in fact.evidence], allowed, "Document Analysis Agent")
            candidate = ScrutinyCandidate(
                run_id=run.id, organization_id=project.organization_id, project_id=project.id,
                document_id=doc.id, document_version_id=version.id,
                candidate_name=version.original_filename,
            )
            db.add(candidate)
            db.flush()
            candidates.append((candidate, version, analysis, evidence))
            analyses.append({"candidate_id": str(candidate.id), "name": version.original_filename,
                             "analysis": _dump(analysis)})

        # One shared baseline keeps every candidate on the same regulatory footing.
        regulatory_query = f"Indian mining plan mine closure requirements {document_type} " + json.dumps(analyses, ensure_ascii=False)[:3500]
        reg_matches = retrieve_regulatory_passages(db, regulatory_query, limit=10)
        reg_evidence = []
        for _, provision, version, source in reg_matches:
            reg_evidence.append({
                "id": f"reg:{provision.id}", "provision": provision.provision_number,
                "section": provision.section_title, "text": provision.text[:3500],
                "source": source.title, "authority": source.issuing_authority,
                "url": source.source_url, "version": version.version_identifier,
                "effective_date": version.effective_date.isoformat() if version.effective_date else None,
                "verification_status": version.verification_status,
            })
        baseline = generate_structured(
            REG_SYSTEM, json.dumps({"project": {"name": project.name, "mine_name": project.mine_name,
                                    "location": project.location, "mineral_type": project.mineral_type,
                                    "description": project.description},
                                    "candidate_analyses": analyses,
                                    "available_regulatory_corpus": reg_evidence}, ensure_ascii=False),
            RegulatoryBaseline,
        )
        regulatory_ids = {row["id"] for row in reg_evidence}
        for requirement in baseline.requirements:
            _validate_ids(requirement.evidence_ids, regulatory_ids, "Regulatory Research Agent")
            if requirement.applicability == "applicable" and requirement.source_id and requirement.source_id not in regulatory_ids:
                raise LLMProviderError("invalid_citations", "The regulatory agent returned an unknown source reference.")
            if requirement.applicability == "applicable" and not requirement.evidence_ids:
                raise LLMProviderError("invalid_citations", "An applicable regulatory requirement lacked a source citation.")
        run.regulatory_state = "available" if reg_evidence else "corpus_empty"

        compliance_payload = []
        for candidate, version, analysis, evidence in candidates:
            result = generate_structured(
                COMP_SYSTEM, json.dumps({"candidate": version.original_filename,
                                         "document_analysis": _dump(analysis),
                                         "document_evidence": evidence,
                                         "common_regulatory_baseline": _dump(baseline),
                                         "regulatory_evidence": reg_evidence}, ensure_ascii=False),
                ComplianceResult,
            )
            valid_proposal = allowed_by_candidate[str(version.id)]
            requirement_by_id = {req.requirement_id: req for req in baseline.requirements
                                 if req.applicability == "applicable"}
            findings_by_id = {finding.requirement_id: finding for finding in result.findings
                              if finding.requirement_id}
            # A model omission cannot silently make an applicable requirement pass.
            for requirement in requirement_by_id.values():
                if requirement.requirement_id not in findings_by_id:
                    result.findings.append(FindingSchema(
                        requirement_id=requirement.requirement_id,
                        classification="insufficient_information", severity="high" if requirement.mandatory else "medium",
                        mandatory_requirement=requirement.mandatory,
                        title=requirement.title,
                        explanation="The compliance agent did not return an assessment for this applicable requirement.",
                        regulatory_evidence=requirement.evidence_ids,
                        corrective_action="Provide a requirement-specific assessment and supporting proposal evidence.",
                    ))
            for finding in result.findings:
                if finding.requirement_id and finding.requirement_id not in requirement_by_id:
                    raise LLMProviderError("invalid_citations", "The compliance agent referenced a requirement outside the shared regulatory baseline.")
                if not finding.requirement_id and finding.regulatory_evidence:
                    raise LLMProviderError("invalid_citations", "A regulatory finding was missing its baseline requirement identifier.")
                _validate_ids(finding.proposal_evidence, valid_proposal, "Compliance Scrutiny Agent")
                _validate_ids(finding.regulatory_evidence, regulatory_ids, "Compliance Scrutiny Agent")
                baseline_requirement = requirement_by_id.get(finding.requirement_id)
                if baseline_requirement:
                    if any(ref not in baseline_requirement.evidence_ids for ref in finding.regulatory_evidence):
                        raise LLMProviderError("invalid_citations", "A finding cited regulatory evidence unrelated to its baseline requirement.")
                    finding.mandatory_requirement = baseline_requirement.mandatory
                    finding.regulatory_evidence = list(dict.fromkeys(
                        finding.regulatory_evidence + baseline_requirement.evidence_ids
                    ))
                    if finding.classification == "not_applicable":
                        finding.classification = "insufficient_information"
                        finding.explanation += " The shared baseline marked this requirement applicable; applicability cannot be overridden by candidate assessment."
                else:
                    finding.mandatory_requirement = False
                if finding.classification == "compliant" and not finding.proposal_evidence:
                    finding.classification = "insufficient_information"
                    finding.explanation += " No supporting proposal evidence was provided; classified as insufficient information."
                db.add(ScrutinyFinding(
                    run_id=run.id, candidate_id=candidate.id,
                    organization_id=project.organization_id, project_id=project.id,
                    agent="compliance_scrutiny", requirement_id=finding.requirement_id,
                    classification=finding.classification, severity=finding.severity,
                    mandatory_requirement=finding.mandatory_requirement,
                    title=finding.title, explanation=finding.explanation,
                    proposal_evidence=[{"id": ref, "source": next((e for e in evidence if e["id"] == ref), None)} for ref in finding.proposal_evidence],
                    regulatory_evidence=[{"id": ref, "source": next((e for e in reg_evidence if e["id"] == ref), None)} for ref in finding.regulatory_evidence],
                    corrective_action=finding.corrective_action,
                ))
            candidate.compliance_status = (
                "non_compliant" if any(f.mandatory_requirement and f.classification == "non_compliant" for f in result.findings)
                else "insufficient_information" if any(f.classification == "insufficient_information" for f in result.findings)
                else "compliant"
            )
            candidate.eligible = candidate_is_eligible(result.findings)
            compliance_payload.append({"candidate_id": str(candidate.id), "name": candidate.candidate_name,
                                       "eligible": candidate.eligible, "findings": _dump(result)})

        # The technical role returns per-candidate scores; a deterministic gate prevents
        # any mandatory violation from winning regardless of a model-supplied score.
        technical = generate_structured(
            TECH_SYSTEM, json.dumps({"document_type": document_type, "candidates": [
                {"candidate_id": row["candidate_id"], "name": row["name"], "eligible": row["eligible"],
                 "analysis": analyses[i]["analysis"], "compliance": row["findings"],
                 "evidence": candidates[i][3]}
                for i, row in enumerate(compliance_payload)]}, ensure_ascii=False), TechnicalComparisonResult,
        )
        evals = {item.candidate_id: item for item in technical.evaluations}
        expected_candidates = {str(candidate.id) for candidate, *_ in candidates}
        if len(evals) != len(technical.evaluations) or set(evals) != expected_candidates:
            raise LLMProviderError("malformed_model_output", "The technical evaluation did not assess every selected candidate exactly once.")
        eligible_candidates = []
        for candidate, version, analysis, evidence in candidates:
            evaluation = evals.get(str(candidate.id))
            if evaluation:
                _validate_ids(evaluation.evidence_ids, allowed_by_candidate[str(version.id)], "Technical Evaluation Agent")
                if not evaluation.evidence_ids:
                    raise LLMProviderError("invalid_citations", "A technical evaluation lacked supporting document evidence.")
                candidate.technical_score = evaluation.score
                candidate.technical_assessment = {
                    **evaluation.model_dump(mode="json"),
                    "document_analysis": {
                        **_dump(analysis),
                        "table_evidence": [{"evidence_id": item["id"], "page_start": item["page_start"],
                                            "page_end": item["page_end"], "tables": item["tables"]}
                                           for item in evidence if item["tables"]],
                    },
                }
            if candidate.eligible:
                eligible_candidates.append(candidate)
        winner = max(eligible_candidates, key=lambda c: (c.technical_score or 0, c.candidate_name)) if eligible_candidates else None
        ranked = sorted(eligible_candidates, key=lambda c: (c.technical_score or 0, c.candidate_name), reverse=True)
        for rank, candidate in enumerate(ranked, 1):
            candidate.rank = rank
        run.recommendation = {
            "agent_execution": {
                "document_analysis": "completed",
                "regulatory_research": "completed",
                "compliance_scrutiny": "completed",
                "technical_evaluation": "completed",
                "orchestrator_validation": "completed",
            },
            "candidate_id": str(winner.id) if winner else None,
            "candidate_name": winner.candidate_name if winner else None,
            "reason": "Highest technical score among candidates without unresolved mandatory compliance findings." if winner else "No candidate is eligible because none passed the mandatory compliance gate.",
            "ranking": [{"candidate_id": str(c.id), "name": c.candidate_name,
                         "score": c.technical_score, "eligible": c.eligible, "rank": c.rank}
                        for c, _, _, _ in candidates],
            "regulatory_limitations": baseline.limitations,
        }
        run.summary = "Comparative scrutiny completed. Regulatory evidence is limited by the corpus and all results require qualified human review."
        run.status = "completed"
        run.completed_at = datetime.now(timezone.utc)
        record(db, user, "scrutiny.completed", "scrutiny_run", str(run.id), organization_id=project.organization_id)
        db.commit()
    except Exception as exc:
        db.rollback()
        persisted_run = db.get(ScrutinyRun, run_id)
        if persisted_run:
            persisted_run.status = "failed"
            persisted_run.error_code = exc.code if isinstance(exc, LLMProviderError) else "scrutiny_failed"
            persisted_run.completed_at = datetime.now(timezone.utc)
            record(db, user, "scrutiny.failed", "scrutiny_run", str(run_id),
                   {"error_code": persisted_run.error_code}, organization_id=project.organization_id)
            db.commit()
        raise
    db.refresh(run)
    return scrutiny_out(db, run)


def scrutiny_out(db: Session, run: ScrutinyRun):
    candidates = db.scalars(select(ScrutinyCandidate).where(ScrutinyCandidate.run_id == run.id).order_by(ScrutinyCandidate.rank.nulls_last(), ScrutinyCandidate.candidate_name)).all()
    result = []
    for candidate in candidates:
        findings = db.scalars(select(ScrutinyFinding).where(ScrutinyFinding.candidate_id == candidate.id).order_by(ScrutinyFinding.severity, ScrutinyFinding.title)).all()
        technical_ids = (candidate.technical_assessment or {}).get("evidence_ids", [])
        analysis = (candidate.technical_assessment or {}).get("document_analysis", {})
        analysis_ids = {ref.get("evidence_id") for fact in analysis.get("facts", [])
                        for ref in fact.get("evidence", []) if ref.get("evidence_id")}
        analysis_ids.update(item.get("evidence_id") for item in analysis.get("table_evidence", [])
                            if item.get("evidence_id"))
        cited_ids = set(technical_ids) | analysis_ids
        cited_uuid_ids = [UUID(ref) for ref in cited_ids]
        cited_rows = db.execute(select(DocumentChunk, DocumentVersion).join(
            DocumentVersion, DocumentVersion.id == DocumentChunk.document_version_id
        ).where(DocumentChunk.id.in_(cited_uuid_ids), DocumentChunk.document_version_id == candidate.document_version_id)).all() if cited_uuid_ids else []
        source_map = {str(chunk.id): {"id": str(chunk.id), "document_name": version.original_filename,
                                      "page_start": chunk.page_start, "page_end": chunk.page_end,
                                      "section": chunk.section_path or [], "excerpt": chunk.text[:2500]}
                      for chunk, version in cited_rows}
        technical_evidence = [source_map[ref] for ref in technical_ids if ref in source_map]
        analysis["evidence"] = list(source_map.values())
        result.append({
            "id": str(candidate.id), "document_id": str(candidate.document_id),
            "version_id": str(candidate.document_version_id), "name": candidate.candidate_name,
            "compliance_status": candidate.compliance_status, "eligible": candidate.eligible,
            "score": candidate.technical_score, "rank": candidate.rank,
            "technical_assessment": candidate.technical_assessment,
            "document_analysis": analysis,
            "technical_evidence": technical_evidence,
            "findings": [{"id": str(f.id), "agent": f.agent, "requirement_id": f.requirement_id,
                          "classification": f.classification, "severity": f.severity,
                          "mandatory": f.mandatory_requirement, "title": f.title,
                          "explanation": f.explanation, "proposal_evidence": f.proposal_evidence,
                          "regulatory_evidence": f.regulatory_evidence,
                          "corrective_action": f.corrective_action} for f in findings],
        })
    return {"id": run.id, "project_id": run.project_id, "status": run.status,
            "document_type": run.document_type, "regulatory_state": run.regulatory_state,
            "error_code": run.error_code,
            "summary": run.summary, "recommendation": run.recommendation,
            "created_at": run.created_at, "completed_at": run.completed_at,
            "candidates": result}
