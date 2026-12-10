"""Inputs and saved records for Company Findings."""

from typing import Any, Dict, List, Literal, Optional
from urllib.parse import quote

from pydantic import BaseModel, ConfigDict, Field, model_validator

FINDING_EVIDENCE_CHANGED = "Finding evidence changed; read the Source again before reporting"
FINDING_HASH_NOT_OBSERVED = "Use the content_hash returned by the document read in this run"
FINDING_DUPLICATE_TASK_NOTE = "The duplicate report did not create a Task."
FINDING_LIMIT_NOTE = "This run reached its limit of three Findings. Additional Findings were not saved."


class FindingLimitReached(ValueError):
    """The run has already saved its three Findings."""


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

    dedupe_key: str = Field(min_length=1, max_length=256)
    title: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    why_it_matters: str = Field(min_length=1)
    uncertainty: Optional[str] = None
    evidence: List[FindingEvidence] = Field(min_length=1)
    proposed_task: Optional[FindingTask] = None


def citation_url(finding_id: str, index: int, link: str) -> str:
    if link.startswith("file://"):
        return f"/company/findings/{quote(finding_id, safe='')}/evidence/{index}"
    return link


class FindingCitation(FindingEvidence):
    open_url: str
    run_id: str
    path: str


class Finding(BaseModel):
    @model_validator(mode="before")
    @classmethod
    def citation_urls(cls, row):
        if isinstance(row, dict):
            return {
                **row,
                "evidence": [
                    {**item, "open_url": citation_url(row["id"], index, item["link"])}
                    for index, item in enumerate(row["evidence"])
                ],
            }
        return row

    id: str
    dedupe_key: str
    goal_id: str
    routine_id: str
    reported_by_run_id: str
    title: str
    summary: str
    why_it_matters: str
    uncertainty: Optional[str] = None
    evidence: List[FindingCitation]
    created_at: int
    task_id: Optional[str] = None
    acknowledged_at: Optional[int] = None
    acknowledged_by: Optional[str] = None
    acknowledgement_interface: Optional[Literal["api", "mcp", "slack"]] = None
    # Raised in Slack: channel_id, channel_name and message_ts.
    acknowledgement_location: Optional[Dict[str, Any]] = None
