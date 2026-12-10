"""Inputs and saved records for Company Findings."""

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class FindingEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(min_length=1)
    link: str = Field(min_length=1)
    content_hash: str = Field(min_length=1)


class FindingTask(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1)
    brief: str = Field(min_length=1)


class FindingReport(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    finding_key: str = Field(min_length=1, max_length=256)
    title: str = Field(min_length=1)
    found: str = Field(min_length=1)
    why_it_matters: str = Field(min_length=1)
    uncertainty: str
    evidence: List[FindingEvidence] = Field(min_length=1)
    proposed_task: Optional[FindingTask] = None


class FindingCitation(FindingEvidence):
    run_id: str
    path: str


class Finding(BaseModel):
    id: str
    finding_key: str
    goal_id: str
    routine_id: str
    run_id: str
    title: str
    found: str
    why_it_matters: str
    uncertainty: str
    evidence: List[FindingCitation]
    created_at: int
    task_id: Optional[str] = None
    acknowledged_at: Optional[int] = None
    acknowledged_by: Optional[str] = None
    acknowledged_via: Optional[str] = None
    acknowledgement_location: Optional[Dict[str, Any]] = None
