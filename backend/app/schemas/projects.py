import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ProjectCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    mine_name: str = Field(min_length=1, max_length=200)
    location: str = Field(min_length=1, max_length=300)
    mineral_type: str = Field(min_length=1, max_length=120)
    description: str | None = None


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    mine_name: str | None = Field(default=None, min_length=1, max_length=200)
    location: str | None = Field(default=None, min_length=1, max_length=300)
    mineral_type: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = None


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    mine_name: str
    location: str
    mineral_type: str
    description: str | None
    status: str
    organization_id: uuid.UUID
    owner_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class DashboardStats(BaseModel):
    total_projects: int
    total_documents: int | None = None
    pending_scrutiny: int | None = None
    completed_scrutiny: int | None = None
    critical_findings: int | None = None
    recent_activity: list[dict] = Field(default_factory=list)
