"""Company-wide observations and Goal Findings with verified citations."""

import time
from typing import Any, Dict, List, Optional
from uuid import uuid4

from pydantic import BaseModel, Field, field_serializer, field_validator

from agno.company.attention import _web_link
from agno.company.execution import _ExecutorAuthorization
from agno.company.intake import _current_reads
from agno.company.routines import _require_routine_goal, _RoutineAuthorization

_INCOMPLETE_EVIDENCE = "Cite only complete documents read with read_goal_source in this run"
_REPORTING_PERMISSIONS = (("findings", "read"), ("findings", "write"), ("sources", "read"))


def _restrict_finding_counts(goals, authority, readable):
    """Check read permission once per page, then apply the Goal boundary of a Routine or Task."""
    if readable and not isinstance(authority, _ExecutorAuthorization):
        return
    for goal in goals:
        if not readable:
            goal["counts"]["findings"] = 0
            continue
        try:
            _finding_goal(goal["id"], authority)
        except PermissionError:
            goal["counts"]["findings"] = 0


def _filter_finding_counts(goals, authority):
    if authority is None or not any(goal["counts"].get("findings") for goal in goals):
        return
    try:
        authority.require("findings", "read")
    except PermissionError:
        _restrict_finding_counts(goals, authority, readable=False)
    else:
        _restrict_finding_counts(goals, authority, readable=True)


async def _afilter_finding_counts(goals, authority):
    if authority is None or not any(goal["counts"].get("findings") for goal in goals):
        return
    try:
        await authority.arequire("findings", "read")
    except PermissionError:
        _restrict_finding_counts(goals, authority, readable=False)
    else:
        _restrict_finding_counts(goals, authority, readable=True)


def _acknowledgement_refusal(authority: Any) -> Optional[str]:
    if isinstance(authority, _RoutineAuthorization):
        if not authority.goal_id:
            return "A Routine requires a configured Goal"
        if not authority.finding_run_id or not authority.routine_id:
            return "This Routine requires the report-finding skill to acknowledge Findings"
    elif isinstance(authority, _ExecutorAuthorization):
        return "Task runs cannot acknowledge Findings"
    return None


def _finding_goal(goal_id: Optional[str], authority: Any) -> Optional[str]:
    if isinstance(authority, _RoutineAuthorization):
        if not authority.goal_id:
            raise PermissionError("A Routine requires a configured Goal")
        if goal_id is None:
            goal_id = authority.goal_id
    _require_routine_goal(goal_id, authority, company_wide=goal_id is None)
    return goal_id


def _check_acknowledgement(authority, finding_id, all_findings):
    refusal = _acknowledgement_refusal(authority)
    if refusal:
        raise PermissionError(refusal)
    if bool(finding_id) == (all_findings is True):
        raise ValueError("Specify either a finding_id or all_findings=true")


def _require_reporting(authority: Any) -> None:
    if authority is not None:
        for resource, action in _REPORTING_PERMISSIONS:
            authority.require(resource, action)


async def _arequire_reporting(authority: Any) -> None:
    if authority is not None:
        for resource, action in _REPORTING_PERMISSIONS:
            await authority.arequire(resource, action)


class FindingEvidence(BaseModel):
    source_id: str
    link: str
    content_hash: str

    # Keep the original link in storage for matching evidence on later reads.
    @field_serializer("link", when_used="json")
    def _public_link(self, link: str) -> Optional[str]:
        return _web_link(link)


class FindingDelivery(BaseModel):
    channel_id: str = Field(min_length=1)
    message_ts: str = Field(min_length=1)
    delivered_at: int


class Finding(BaseModel):
    id: str
    goal_id: Optional[str] = None
    routine_id: Optional[str] = None
    schedule_run_id: Optional[str] = None
    agent_id: Optional[str] = None
    team_id: Optional[str] = None
    run_id: Optional[str] = None
    key: Optional[str] = Field(default=None, min_length=1, max_length=160)
    title: Optional[str] = Field(default=None, min_length=1, max_length=255)
    finding: str = Field(min_length=1)
    why_it_matters: Optional[str] = Field(default=None, min_length=1)
    uncertainty: Optional[str] = None
    recommendation: Optional[str] = None
    evidence: List[FindingEvidence] = Field(default_factory=list)
    created_at: int
    delivery: Optional[FindingDelivery] = None
    acknowledged_at: Optional[int] = None
    acknowledged_by: Optional[str] = None

    @field_validator("evidence", mode="before")
    @classmethod
    def _empty_evidence(cls, value: Any) -> Any:
        return [] if value is None else value

    @field_validator("key", "title", "finding", "why_it_matters", "uncertainty", "recommendation", mode="before")
    @classmethod
    def _trim_text(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value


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


def _build_finding(context, authority, evidence_links, *, goal_id=None, agent=None, team=None, **fields):
    routine = authority if isinstance(authority, _RoutineAuthorization) else None
    if routine is not None and (not routine.finding_run_id or not routine.routine_id):
        raise PermissionError("This Routine requires the report-finding skill to report Findings")
    goal_id = _finding_goal(goal_id, authority)
    if not getattr(context, "run_id", None):
        raise ValueError("Reporting a Finding requires a run context")
    return Finding(
        id=str(uuid4()),
        goal_id=goal_id,
        routine_id=routine.routine_id if routine else None,
        schedule_run_id=routine.finding_run_id if routine else None,
        agent_id=getattr(agent, "id", None),
        team_id=getattr(team, "id", None),
        run_id=context.run_id,
        created_at=int(time.time()),
        evidence=_evidence(context, evidence_links or []) if goal_id is not None or evidence_links else [],
        **fields,
    ).model_dump()


def _report_result(result):
    row, created = result
    if row is None:
        return {"limit_reached": True, "note": "Three new Findings already reported. Stop reporting for this run."}
    return {"id": row["id"], "key": row["key"], "created": created}
