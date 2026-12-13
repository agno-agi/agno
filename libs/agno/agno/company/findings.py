"""Build a Finding from documents the reporting Routine actually read."""

import time
from typing import Any, Dict, List, Optional
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from agno.company.intake import _current_reads
from agno.company.routines import _RoutineAuthorization

_INCOMPLETE_EVIDENCE = "Cite only complete documents read with read_goal_source in this run"


class FindingEvidence(BaseModel):
    source_id: str
    link: str
    content_hash: str


class FindingDelivery(BaseModel):
    channel_id: str = Field(min_length=1)
    message_ts: str = Field(min_length=1)
    delivered_at: int


class Finding(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    id: str
    goal_id: str
    routine_id: str
    schedule_run_id: str
    run_id: str
    key: str = Field(min_length=1, max_length=160)
    title: str = Field(min_length=1, max_length=255)
    finding: str = Field(min_length=1)
    why_it_matters: str = Field(min_length=1)
    uncertainty: Optional[str] = None
    recommendation: Optional[str] = None
    evidence: List[FindingEvidence] = Field(min_length=1)
    created_at: int
    delivery: Optional[FindingDelivery] = None
    acknowledged_at: Optional[int] = None
    acknowledged_by: Optional[str] = None


def _evidence(context: Any, links: List[str]) -> List[FindingEvidence]:
    # A hash covers an entire document even when the reader returned only the first page.
    # Only join fragments of the same version. A gap or a version change needs another read.
    selected = dict.fromkeys(links)
    progress: Dict[str, tuple] = {}
    for args, doc in _current_reads(context):
        link = doc.get("link")
        if link not in selected or doc.get("run_id") != context.run_id or not doc.get("content"):
            continue
        if not doc.get("path") or doc["path"] != args.get("path") or not doc.get("content_hash"):
            continue
        reference = FindingEvidence.model_validate(doc)
        offset = doc["content_offset"]
        previous, end, _ = progress.get(link, (None, 0, False))
        if reference != previous:
            end = 0
        if offset <= end:
            end = max(end, offset + len(doc["content"]))
        progress[link] = (reference, end, end == doc["content_length"])

    if not selected or any(link not in progress or not progress[link][2] for link in selected):
        raise ValueError(_INCOMPLETE_EVIDENCE)
    return [progress[link][0] for link in selected]


def _build_finding(context, authority, evidence_links, **fields):
    if not isinstance(authority, _RoutineAuthorization) or not authority.finding_run_id:
        raise PermissionError("Only a Routine configured with report-finding can report Findings")
    return Finding(
        id=str(uuid4()),
        goal_id=authority.goal_id,
        routine_id=authority.routine_id,
        schedule_run_id=authority.finding_run_id,
        run_id=context.run_id,
        created_at=int(time.time()),
        evidence=_evidence(context, evidence_links),
        **fields,
    ).model_dump()


def _report_result(result):
    row, created = result
    if row is None:
        return {"limit_reached": True, "note": "Three new Findings already reported. Stop reporting for this run."}
    return {"id": row["id"], "key": row["key"], "created": created}
