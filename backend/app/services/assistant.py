import json
import re
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.authorization import is_platform_admin, project_access
from app.core.config import get_settings
from app.models.documents import Conversation, ConversationMessage, DocumentChunk, DocumentVersion, RegulatoryProvision, RegulatoryVersion, ScrutinyCandidate, ScrutinyFinding, ScrutinyRun
from app.models.entities import AuditLog, Project, User
from app.services.audit import record
from app.services.llm_provider import LLMProviderError, ProviderResult, generate_claims
from app.services.retrieval import retrieve_project_chunks, retrieve_regulatory_passages


REGULATORY_TERMS = re.compile(r"\b(regulation|regulatory|statutory|act|rule|clause|provision|compliance|standard|requirement|guideline)\b", re.I)
WATER_DEMAND = re.compile(r"(?:water\s+)?(?:demand|requirement|consumption)\b[^\n.;]{0,60}?(\d[\d,]*(?:\.\d+)?)\s*(KLD|KL\s*/\s*day|m3\s*/\s*day|m³\s*/\s*day)\b", re.I)
WATER_SUPPLY = re.compile(r"(?:available\s+water\s+supply|water\s+supply|supply\s+available|available\s+supply)\b[^\n.;]{0,60}?(\d[\d,]*(?:\.\d+)?)\s*(KLD|KL\s*/\s*day|m3\s*/\s*day|m³\s*/\s*day)\b", re.I)
WATER_DEMAND_TABLE_TOTAL = re.compile(r"\bTotal\s*(?:\|\s*)?(\d[\d,]*(?:\.\d+)?)\s*(?:\|\s*)?Illustrative demand\b", re.I)
WATER_SUPPLY_TABLE_TOTAL = re.compile(r"\bTotal available\s*(?:\|\s*)?(\d[\d,]*(?:\.\d+)?)\s*(?:\|\s*)?Illustrative source estimate\b", re.I)


def authorize_project(db: Session, user: User, project_id: UUID) -> Project:
    return project_access(db, user, project_id)


def get_owned_conversation(db: Session, user: User, project: Project, conversation_id: UUID) -> Conversation:
    conversation = db.scalar(select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.project_id == project.id,
        Conversation.organization_id == project.organization_id,
        Conversation.owner_id == user.id,
    ))
    if not conversation:
        raise HTTPException(404, "Conversation not found")
    return conversation


def conversation_out(conversation: Conversation):
    last = conversation.updated_at
    return {"id": conversation.id, "project_id": conversation.project_id, "title": conversation.title,
            "created_at": conversation.created_at, "updated_at": conversation.updated_at, "last_message_at": last,
            "message_count": len(conversation.messages) if conversation.messages else 0}


def message_out(message: ConversationMessage):
    return {"id": message.id, "role": message.role, "content": message.content,
            "citations": message.citations or [], "created_at": message.created_at}


def _build_evidence(db: Session, project: Project, question: str):
    settings = get_settings()
    documents, retrieval_mode = retrieve_project_chunks(db, project, question, limit=settings.assistant_top_k)
    citations = []
    context_sections = []
    used_chars = 0
    for score, chunk, document, version in documents:
        evidence_id = str(chunk.id)
        excerpt = chunk.text.strip()
        remaining = settings.assistant_context_chars - used_chars
        if remaining <= 0:
            break
        excerpt = excerpt[:min(3500, remaining)]
        if not excerpt:
            continue
        entry = {
            "id": evidence_id, "evidence_type": "document", "document_id": str(document.id),
            "version_id": str(version.id), "document_name": version.original_filename,
            "document_title": document.title, "version_number": version.version_number,
            "page_start": chunk.page_start, "page_end": chunk.page_end,
            "section_path": chunk.section_path or [], "excerpt": excerpt,
            "extraction_method": version.extraction_method, "sha256": version.sha256,
        }
        citations.append(entry)
        context_sections.append(json.dumps(entry, ensure_ascii=False))
        used_chars += len(excerpt)

    regulatory_matches = []
    if REGULATORY_TERMS.search(question):
        regulatory_matches = retrieve_regulatory_passages(db, question)
    for _, provision, version, source in regulatory_matches:
        remaining = settings.assistant_context_chars - used_chars
        if remaining <= 0:
            break
        excerpt = provision.text[:min(3000, remaining)]
        entry = {
            "id": f"reg:{provision.id}", "evidence_type": "regulatory",
            "page_start": provision.page_number,
            "page_end": provision.page_number, "section_path": [provision.section_title] if provision.section_title else [],
            "excerpt": excerpt, "regulatory_source": {
                "publication": source.title, "issuing_authority": source.issuing_authority,
                "url": source.source_url, "version": version.version_identifier,
                "publication_date": version.publication_date.isoformat() if version.publication_date else None,
                "effective_date": version.effective_date.isoformat() if version.effective_date else None,
                "clause": provision.provision_number, "verification_status": version.verification_status,
                "approval_status": version.approval_status,
            },
        }
        citations.append(entry)
        context_sections.append(json.dumps(entry, ensure_ascii=False))
        used_chars += len(excerpt)

    # Follow-up chat may cite the latest completed scrutiny result, but only from
    # this already-authorized project. Source excerpts remain attached for review.
    latest_run = db.scalar(select(ScrutinyRun).where(
        ScrutinyRun.organization_id == project.organization_id,
        ScrutinyRun.project_id == project.id,
        ScrutinyRun.status == "completed",
    ).order_by(ScrutinyRun.completed_at.desc()).limit(1))
    if latest_run:
        run_candidates = db.scalars(select(ScrutinyCandidate).where(
            ScrutinyCandidate.run_id == latest_run.id,
            ScrutinyCandidate.organization_id == project.organization_id,
            ScrutinyCandidate.project_id == project.id,
        )).all()
        recommendation_text = json.dumps(latest_run.recommendation or {}, ensure_ascii=False)
        candidate_summaries = [{"name": item.candidate_name, "eligible": item.eligible,
                                "score": item.technical_score, "rank": item.rank,
                                "technical_summary": (item.technical_assessment or {}).get("summary"),
                                "evidence_ids": (item.technical_assessment or {}).get("evidence_ids", [])}
                               for item in run_candidates]
        summary_remaining = max(0, settings.assistant_context_chars - used_chars)
        summary_excerpt = (
            f"Stored scrutiny run {latest_run.id}; type={latest_run.document_type}; "
            f"regulatory_state={latest_run.regulatory_state}; recommendation={recommendation_text}; "
            f"candidate evaluations={json.dumps(candidate_summaries, ensure_ascii=False)}; "
            f"limitations={latest_run.summary or ''}"
        )[:min(3500, summary_remaining)]
        if summary_excerpt:
            entry = {"id": f"scrutiny-run:{latest_run.id}", "evidence_type": "scrutiny",
                     "document_name": "Stored scrutiny report", "section_path": [],
                     "excerpt": summary_excerpt, "scrutiny_run_id": str(latest_run.id),
                     "recommendation": latest_run.recommendation or {}}
            citations.append(entry)
            context_sections.append(json.dumps(entry, ensure_ascii=False))
            used_chars += len(summary_excerpt)
        result_rows = db.execute(select(ScrutinyFinding, ScrutinyCandidate, DocumentVersion)
            .join(ScrutinyCandidate, ScrutinyCandidate.id == ScrutinyFinding.candidate_id)
            .join(DocumentVersion, DocumentVersion.id == ScrutinyCandidate.document_version_id)
            .where(ScrutinyFinding.run_id == latest_run.id)
            .order_by(ScrutinyFinding.severity, ScrutinyFinding.title).limit(30)).all()
        for finding, candidate, version in result_rows:
            remaining = settings.assistant_context_chars - used_chars
            if remaining <= 0:
                break
            proposal = finding.proposal_evidence or []
            regulations = finding.regulatory_evidence or []
            source_text = " ".join(
                str(ref.get("source", {}).get("excerpt", ""))
                for ref in proposal if isinstance(ref, dict) and isinstance(ref.get("source"), dict)
            )
            excerpt = (
                f"Stored preliminary scrutiny result for {candidate.candidate_name}. "
                f"Classification: {finding.classification}; severity: {finding.severity}; "
                f"mandatory: {finding.mandatory_requirement}. Finding: {finding.title}. "
                f"Explanation: {finding.explanation}. Corrective action: {finding.corrective_action or 'Not specified'}. "
                f"Underlying plan evidence: {source_text}. Regulatory references: "
                f"{json.dumps(regulations, ensure_ascii=False)[:1500]}"
            )[:min(3000, remaining)]
            entry = {
                "id": f"scrutiny:{finding.id}", "evidence_type": "scrutiny",
                "document_id": str(candidate.document_id), "version_id": str(candidate.document_version_id),
                "document_name": version.original_filename, "version_number": version.version_number,
                "page_start": next((ref.get("source", {}).get("page_start") for ref in proposal
                                     if isinstance(ref, dict) and isinstance(ref.get("source"), dict)), None),
                "page_end": next((ref.get("source", {}).get("page_end") for ref in proposal
                                   if isinstance(ref, dict) and isinstance(ref.get("source"), dict)), None),
                "section_path": [], "excerpt": excerpt,
                "scrutiny_run_id": str(latest_run.id),
                "classification": finding.classification,
                "regulatory_evidence": regulations,
            }
            citations.append(entry)
            context_sections.append(json.dumps(entry, ensure_ascii=False))
            used_chars += len(excerpt)
    return citations, "\n".join(context_sections), retrieval_mode, len(documents), len(regulatory_matches)


def _validate_claims(result: ProviderResult, citations: list[dict]) -> str:
    evidence = {item["id"]: item for item in citations}
    display = []
    labels = {
        "explicit_fact": "Explicitly stated",
        "calculation": "Calculation",
        "inference": "Inference",
        "missing_evidence": "Missing or insufficient evidence",
        "regulatory_requirement": "Regulatory reference (preliminary)",
        "assumption": "Assumption",
    }
    for claim in result.claims:
        if claim.kind == "missing_evidence":
            if claim.evidence_ids:
                raise LLMProviderError("invalid_citations", "The AI response included invalid evidence references.")
        else:
            if not claim.evidence_ids or any(reference not in evidence for reference in claim.evidence_ids):
                raise LLMProviderError("invalid_citations", "The AI response included invalid evidence references.")
            if claim.kind == "regulatory_requirement":
                if not any(evidence[ref]["evidence_type"] == "regulatory" for ref in claim.evidence_ids):
                    raise LLMProviderError("invalid_citations", "The AI response included invalid regulatory references.")
        display.append(f"{labels[claim.kind]}: {claim.text.strip()}")
    return "\n\n".join(display)


def calculate_water_balance(citations: list[dict], question: str):
    """Calculate matching demand/supply values from cited project text, without model arithmetic."""
    if not re.search(r"\b(?:water\s+)?(?:balance|demand|supply|consumption)\b", question, re.I):
        return None
    demands = []
    supplies = []
    normalize_unit = lambda unit: "KLD" if unit.lower().replace(" ", "") in {"kld", "kl/day", "m3/day", "m³/day"} else unit
    for item in citations:
        if item["evidence_type"] != "document":
            continue
        for match in WATER_DEMAND.finditer(item["excerpt"]):
            demands.append((float(match.group(1).replace(",", "")), normalize_unit(match.group(2)), item["id"]))
        for match in WATER_SUPPLY.finditer(item["excerpt"]):
            supplies.append((float(match.group(1).replace(",", "")), normalize_unit(match.group(2)), item["id"]))
        excerpt = item["excerpt"]
        if re.search(r"Narrative estimate\s*\(KLD\)", excerpt, re.I):
            for match in WATER_DEMAND_TABLE_TOTAL.finditer(excerpt):
                demands.append((float(match.group(1).replace(",", "")), "KLD", item["id"]))
        if re.search(r"Quantity\s*\(KLD\)", excerpt, re.I):
            for match in WATER_SUPPLY_TABLE_TOTAL.finditer(excerpt):
                supplies.append((float(match.group(1).replace(",", "")), "KLD", item["id"]))
    demand_values = {(value, unit) for value, unit, _ in demands}
    supply_values = {(value, unit) for value, unit, _ in supplies}
    if len(demand_values) != 1 or len(supply_values) != 1:
        return None
    demand, demand_unit = next(iter(demand_values))
    supply, supply_unit = next(iter(supply_values))
    if demand_unit != supply_unit:
        return None
    difference = supply - demand
    phrase = "exceeds demand by" if difference >= 0 else "is below demand by"
    evidence_ids = sorted({entry[2] for entry in demands + supplies})
    value = f"{abs(difference):g} {demand_unit}"
    return {
        "kind": "calculation",
        "text": f"Independent calculation from the cited plan values: demand is {demand:g} {demand_unit}; available supply is {supply:g} {supply_unit}; supply {phrase} {value} (supply − demand = {difference:g} {demand_unit}). This arithmetic difference alone does not establish that the supply is reliable or sufficient across seasons, losses, reuse, and peak demand.",
        "evidence_ids": evidence_ids,
    }


def send_message(db: Session, user: User, project_id: UUID, conversation: Conversation, content: str):
    project = authorize_project(db, user, project_id)
    get_owned_conversation(db, user, project, conversation.id)
    content = content.strip()
    if not content or len(content) > 4000:
        raise HTTPException(422, "Message must contain 1 to 4000 characters")
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=1)
    recent_count = db.scalar(select(func.count(ConversationMessage.id)).join(Conversation, Conversation.id == ConversationMessage.conversation_id).where(Conversation.owner_id == user.id, ConversationMessage.role == "user", ConversationMessage.created_at >= cutoff)) or 0
    if recent_count >= 10:
        raise HTTPException(429, "Assistant message rate limit reached. Please wait and retry.")

    from app.services.llm_provider import ensure_configured
    ensure_configured()
    history = db.scalars(select(ConversationMessage).where(ConversationMessage.conversation_id == conversation.id).order_by(ConversationMessage.created_at.desc()).limit(8)).all()
    history.reverse()
    retrieval_query = content
    prior_questions = [item.content for item in history if item.role == "user"]
    if len(content) < 120 and prior_questions:
        retrieval_query = prior_questions[-1] + "\n" + content
    citations, evidence_text, retrieval_mode, document_count, regulatory_count = _build_evidence(db, project, retrieval_query)
    if not citations:
        answer = "I could not find supporting passages in this project's processed documents or approved regulatory knowledge. Please upload/process the relevant plan or provide a more specific question."
        citation_ids = set()
    else:
        provider_result = generate_claims(evidence_text, [{"role": item.role, "content": item.content} for item in history], content)
        deterministic_calculation = calculate_water_balance(citations, content)
        if deterministic_calculation:
            provider_result.claims = [claim for claim in provider_result.claims if claim.kind != "calculation"]
        answer = _validate_claims(provider_result, citations)
        if deterministic_calculation:
            answer = f"{answer}\n\n{deterministic_calculation['text']}" if answer else deterministic_calculation["text"]
        citation_ids = {reference for claim in provider_result.claims for reference in claim.evidence_ids}
        if deterministic_calculation:
            citation_ids.update(deterministic_calculation["evidence_ids"])
        if not answer:
            raise LLMProviderError("empty_model_output", "The AI provider returned no usable evidence-grounded answer.")
    selected_citations = [item for item in citations if item["id"] in citation_ids]
    user_message = ConversationMessage(conversation_id=conversation.id, role="user", content=content, citations=[])
    assistant_message = ConversationMessage(conversation_id=conversation.id, role="assistant", content=answer, citations=selected_citations)
    db.add_all([user_message, assistant_message])
    if conversation.title == "New conversation":
        conversation.title = content[:197] + ("…" if len(content) > 197 else "")
    conversation.updated_at = datetime.now(timezone.utc)
    record(db, user, "assistant.message_completed", "conversation", str(conversation.id), {
        "retrieval_mode": retrieval_mode, "document_evidence_count": document_count,
        "regulatory_evidence_count": regulatory_count, "citation_count": len(selected_citations),
    }, organization_id=project.organization_id)
    db.commit()
    db.refresh(user_message)
    db.refresh(assistant_message)
    db.refresh(conversation)
    return message_out(user_message), message_out(assistant_message), {"mode": retrieval_mode, "document_evidence_count": document_count, "regulatory_evidence_count": regulatory_count}
