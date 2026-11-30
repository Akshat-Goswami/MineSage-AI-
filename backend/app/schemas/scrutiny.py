from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class ScrutinyStart(BaseModel):
    version_ids: list[UUID] = Field(min_length=1, max_length=4)
    document_type: Literal["mining_plan", "mine_closure_plan", "combined"] = "mining_plan"


class EvidenceRef(BaseModel):
    evidence_id: str
    claim: str = Field(min_length=1, max_length=1200)


class ExtractedFact(BaseModel):
    name: str
    value: str
    evidence: list[EvidenceRef] = Field(default_factory=list, max_length=8)


class DocumentAnalysis(BaseModel):
    summary: str
    facts: list[ExtractedFact] = Field(default_factory=list, max_length=80)
    missing_sections: list[str] = Field(default_factory=list, max_length=50)
    inconsistencies: list[str] = Field(default_factory=list, max_length=50)
    evidence_ids: list[str] = Field(default_factory=list, max_length=100)


class Requirement(BaseModel):
    requirement_id: str
    title: str
    provision: str | None = None
    source_id: str | None = None
    applicability: Literal["applicable", "not_applicable", "uncertain"]
    mandatory: bool = False
    rationale: str
    evidence_ids: list[str] = Field(default_factory=list, max_length=8)


class RegulatoryBaseline(BaseModel):
    limitations: list[str] = Field(default_factory=list)
    requirements: list[Requirement] = Field(default_factory=list, max_length=100)


class Finding(BaseModel):
    requirement_id: str | None = None
    classification: Literal["compliant", "non_compliant", "partially_compliant", "insufficient_information", "not_applicable"]
    severity: Literal["critical", "high", "medium", "low", "informational"] = "informational"
    mandatory_requirement: bool = False
    title: str
    explanation: str
    proposal_evidence: list[str] = Field(default_factory=list, max_length=12)
    regulatory_evidence: list[str] = Field(default_factory=list, max_length=12)
    corrective_action: str | None = None


class ComplianceResult(BaseModel):
    findings: list[Finding] = Field(default_factory=list, max_length=150)
    summary: str


class TechnicalResult(BaseModel):
    score: int = Field(ge=0, le=100)
    strengths: list[str] = Field(default_factory=list, max_length=30)
    weaknesses: list[str] = Field(default_factory=list, max_length=30)
    operational_risks: list[str] = Field(default_factory=list, max_length=30)
    summary: str


class CandidateTechnical(BaseModel):
    candidate_id: str
    score: int = Field(ge=0, le=100)
    strengths: list[str] = Field(default_factory=list, max_length=30)
    weaknesses: list[str] = Field(default_factory=list, max_length=30)
    operational_risks: list[str] = Field(default_factory=list, max_length=30)
    summary: str
    evidence_ids: list[str] = Field(default_factory=list, max_length=30)


class TechnicalComparisonResult(BaseModel):
    evaluations: list[CandidateTechnical] = Field(default_factory=list, max_length=10)


class ScrutinyOut(BaseModel):
    id: UUID
    project_id: UUID
    status: str
    document_type: str
    regulatory_state: str
    summary: str | None
    recommendation: dict | None
    created_at: datetime
    completed_at: datetime | None
    candidates: list[dict]

