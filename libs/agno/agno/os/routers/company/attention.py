"""Company Attention reads. The list and its badges select the same saved decisions."""

from collections import Counter
from typing import Any, Dict, List, Literal, Optional, Tuple, get_args

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ValidationError, field_validator

from agno.company.attention import DecisionKind, decision_kind
from agno.company.execution import _call, _executor, _ExecutorAuthorization
from agno.db.schemas.findings import citation_url
from agno.db.schemas.service_accounts import SERVICE_ACCOUNT_PRINCIPAL_PREFIX
from agno.db.schemas.tasks import task_run_id, task_waiting_since
from agno.os.auth import INTERNAL_SCHEDULER_USER_ID, get_authentication_dependency
from agno.os.authz.run_context import request_authorization
from agno.os.middleware.jwt import is_reserved_principal
from agno.os.routers.run_permissions import _require_endpoint_permission
from agno.os.schema import PaginatedResponse, PaginationInfo
from agno.run.authorization import _aallowed


class AttentionAction(BaseModel):
    name: Literal["open", "answer", "acknowledge"]
    label: str
    attempt: Optional[int] = None


CreatorType = Literal["user", "routine", "schedule", "service_account", "unknown"]


class AttentionCreator(BaseModel):
    type: CreatorType
    id: Optional[str] = None


def _created_by(row: Dict[str, Any]) -> AttentionCreator:
    if row.get("origin") == "routine" or row.get("routine_id"):
        return AttentionCreator(type="routine", id=row.get("routine_id"))
    history = row.get("transitions") or []
    if history and (creator := history[0].get("created_by")):
        return AttentionCreator(**creator)
    user = row.get("user_id")
    if user == INTERNAL_SCHEDULER_USER_ID:
        return AttentionCreator(type="schedule")
    if isinstance(user, str) and user.startswith(SERVICE_ACCOUNT_PRINCIPAL_PREFIX):
        return AttentionCreator(type="service_account", id=user)
    if user and not is_reserved_principal(user):
        return AttentionCreator(type="user", id=user)
    return AttentionCreator(type="unknown")


class AttentionSource(BaseModel):
    """One Source record a Routine proposed the Task from."""

    source_id: str
    type: Optional[str] = None
    reference: Optional[str] = None
    link: Optional[str] = None

    @field_validator("link", mode="before")
    @classmethod
    def _web_link(cls, link: Any) -> Optional[str]:
        return link if isinstance(link, str) and link.startswith(("http://", "https://")) else None


class AttentionItem(BaseModel):
    kind: DecisionKind
    record_id: str
    record_type: Literal["project", "task", "finding"]
    finding_id: Optional[str] = None
    proposal_brief: Optional[str] = None
    title: str
    project_id: Optional[str]
    goal_id: Optional[str]
    question: Optional[str]
    reason: Optional[str]
    created_by: AttentionCreator
    sources: List[AttentionSource] = []
    waiting_on_user_id: Optional[str]
    waiting_since: int
    actions: List[AttentionAction]


class AttentionCounts(BaseModel):
    total_count: int
    by_kind: Dict[DecisionKind, int]


def _outcome_recipient(row: Dict[str, Any]) -> Tuple[Dict[str, Any], Optional[str]]:
    transitions: List[Dict[str, Any]] = row.get("transitions") or []
    history = reversed(transitions)
    attempt = next((entry for entry in history if entry.get("attempt")), {})
    result = row.get("result") or {}
    job_id = row.get("job_id")
    if not attempt or not result or job_id != task_run_id(row["id"], attempt["attempt"]):
        return {}, None
    if result.get("run_id") is not None and result["run_id"] != job_id:
        return {}, None
    starter = attempt.get("started_by")
    if is_reserved_principal(starter):
        return attempt, None
    if attempt.get("from") == "ready" and attempt.get("automatic_dispatch") is not False:
        # Automatic pickup records the accepting person as starter. Older attempts have no dispatch
        # flag, so use the Routine receipt unless the history identifies a separate human start.
        acceptance = next((entry for entry in history if entry.get("target") == "ready"), {})
        if acceptance.get("auto_accept") and acceptance.get("user_id") == starter and not attempt.get("requested_from"):
            return attempt, None
    return attempt, starter or None


async def _can_answer(request: Request, registry: Any, row: Dict[str, Any], attempt: Dict[str, Any]) -> bool:
    worker_type, worker_id = row.get("executor_type"), row.get("executor_id")
    if not worker_type or not worker_id or not attempt:
        return False
    try:
        await _require_endpoint_permission(request, f"/{worker_type}s/{worker_id}/runs", "POST", action="accept")
        _executor(registry, worker_type, worker_id, accepting=True)
    except ValueError:
        return False
    except HTTPException as exc:
        if exc.status_code not in {403, 409}:
            raise
        return False
    return True


def get_attention_router(agent_os: Any) -> APIRouter:
    router = APIRouter(dependencies=[Depends(get_authentication_dependency(agent_os.settings))])

    async def decisions(
        request: Request,
        view: Literal["all", "me", "shared", "team"] = Query(
            "team", description="All readable decisions, your own decisions, shared decisions, or the legacy Team view."
        ),
        creator_type: Optional[CreatorType] = None,
        creator_id: Optional[str] = None,
        goal_id: Optional[str] = None,
        kind: Optional[DecisionKind] = None,
    ):
        authority = request_authorization(request)
        tasks = await _aallowed(authority, "tasks", "read")
        projects = await _aallowed(authority, "projects", "read")
        findings = await _aallowed(authority, "findings", "read") and await _aallowed(authority, "goals", "read")
        if not (tasks or projects or findings):
            raise HTTPException(403, "Attention requires access to Tasks, Projects or Findings")
        # A deployment security key authenticates a request but carries no personal identity.
        user = (
            getattr(request.state, "user_id", None)
            if getattr(request.state, "claims", None) and getattr(request.state, "authenticated", False)
            else None
        )
        if view == "me" and not user:
            raise HTTPException(403, "Personal Attention requires an authenticated user identity")
        if agent_os._company_db is None:
            raise HTTPException(503, "Company requires a database")
        try:
            rows = await _call(
                agent_os._company_db,
                "get_attention_candidates",
                projects=projects,
                tasks=tasks,
                goal_id=goal_id,
                findings=findings,
            )
        except NotImplementedError as exc:
            raise HTTPException(503, str(exc)) from exc
        found = []
        for row in rows:
            if (
                isinstance(authority, _ExecutorAuthorization)
                and (authority.goal_id is not None or authority.task_id is not None)
                and row.get("goal_id") != authority.goal_id
            ):
                continue
            project = "name" in row
            decision = decision_kind(row, project)
            if decision is None or (kind is not None and kind != decision):
                continue
            if row.get("project_status") == "proposed" and decision in {"proposed", "needs_input", "failed"}:
                continue
            if decision in {"needs_input", "failed", "in_review"}:
                attempt, recipient = _outcome_recipient(row)
            else:
                attempt, recipient = {}, None
            if view == "me" and recipient != user:
                continue
            # Legacy Team also includes personal outcomes on deployments without a signed-in identity.
            if recipient and (view == "shared" or (view == "team" and user)):
                continue
            creator = _created_by(row)
            if (creator_type is not None and creator.type != creator_type) or (
                creator_id is not None and creator.id != creator_id
            ):
                continue
            found.append((decision, row, attempt, task_waiting_since(row), creator, recipient))
        return found

    @router.get("/attention/counts", response_model=AttentionCounts)
    async def counts(found=Depends(decisions)) -> AttentionCounts:
        totals = Counter(entry[0] for entry in found)
        return AttentionCounts(total_count=len(found), by_kind={kind: totals[kind] for kind in get_args(DecisionKind)})

    @router.get("/attention/items", response_model=PaginatedResponse[AttentionItem])
    async def items(
        request: Request, page: int = Query(1, ge=1), limit: int = Query(20, ge=1, le=1000), found=Depends(decisions)
    ) -> PaginatedResponse[AttentionItem]:
        found.sort(key=lambda entry: (entry[3], entry[0] == "project_proposed", entry[1]["id"]))
        data = []
        authority = request_authorization(request)
        can_write = not isinstance(authority, _ExecutorAuthorization) and await _aallowed(authority, "tasks", "write")
        can_acknowledge = (
            not isinstance(authority, _ExecutorAuthorization)
            and await _aallowed(authority, "findings", "write")
            and not getattr(request.state, "is_internal_service", False)
            and not is_reserved_principal(getattr(request.state, "user_id", None))
        )
        can_read_sources = await _aallowed(authority, "sources", "read")
        # Each Source is read once for the page, however many Tasks were proposed from it.
        known: Dict[str, Dict[str, Any]] = {}

        async def sources(row: Dict[str, Any]) -> List[AttentionSource]:
            # Only a Routine saves evidence the OS wrote. A person can write evidence on their own Task by hand.
            if not can_read_sources or row.get("origin") != "routine":
                return []
            task = await _call(agent_os._company_db, "get_task", row["id"]) or {}
            found_sources = []
            local_citations = {
                (item["source_id"], item["link"], item["content_hash"]): citation_url(
                    row["finding_id"], index, item["link"]
                )
                for index, item in enumerate(row.get("finding_evidence") or [])
                if item["link"].startswith("file://")
            }
            for record in task.get("evidence") or []:
                try:
                    source = AttentionSource.model_validate(record)
                except ValidationError:
                    continue
                if source.source_id not in known:
                    # An archived Source keeps its name on the work it proposed.
                    known[source.source_id] = (
                        await _call(agent_os._company_db, "get_source", source.source_id, include_deleted=True) or {}
                    )
                if (
                    local_citations
                    and isinstance(record.get("link"), str)
                    and isinstance(record.get("content_hash"), str)
                ):
                    source.link = local_citations.get(
                        (source.source_id, record["link"], record["content_hash"]), source.link
                    )
                saved = known[source.source_id]
                source.type, source.reference = saved.get("type"), saved.get("reference")
                found_sources.append(source)
            return found_sources

        def finding_sources(finding_id, evidence):
            if not can_read_sources:
                return []
            links = []
            for index, item in enumerate(evidence):
                source = AttentionSource.model_validate(item)
                if item["link"].startswith("file://"):
                    source.link = citation_url(finding_id, index, item["link"])
                links.append(source)
            return links

        for kind, row, attempt, since, creator, recipient in found[(page - 1) * limit : page * limit]:
            project = kind == "project_proposed"
            result = row.get("result") or {}
            actions = [AttentionAction(name="open", label="Open Project" if project else "Open Task")]
            if kind == "finding":
                actions = [AttentionAction(name="open", label="Open Finding")]
                if can_acknowledge:
                    actions.append(AttentionAction(name="acknowledge", label="Acknowledge"))
            if kind == "needs_input" and can_write and await _can_answer(request, agent_os.registry, row, attempt):
                actions.append(
                    AttentionAction(name="answer", label="Answer and return to Ready", attempt=attempt["attempt"])
                )
            reason = (
                row.get("outcome") if project else row.get("brief") if kind == "proposed" else result.get("content")
            )
            if kind == "finding":
                citations = finding_sources(row["id"], row["evidence"])
                reason = row["why_it_matters"]
            elif kind == "proposed" and row.get("finding_id"):
                citations = await sources(row)
                reason = row["finding_reason"]
            else:
                citations = [] if project else await sources(row)
            if not isinstance(reason, str):
                reason = next(
                    (entry["reason"] for entry in reversed(row.get("transitions") or []) if entry.get("reason")), None
                )
            data.append(
                AttentionItem(
                    kind=kind,
                    record_id=row["id"],
                    record_type="finding" if kind == "finding" else "project" if project else "task",
                    finding_id=row["id"] if kind == "finding" else row.get("finding_id"),
                    proposal_brief=row.get("brief") if kind == "proposed" and row.get("finding_id") else None,
                    title=row["name"] if project else row["title"],
                    project_id=row["id"] if project else row.get("project_id"),
                    goal_id=row.get("goal_id"),
                    question=result.get("needs_input") if kind == "needs_input" else None,
                    reason=reason,
                    created_by=creator,
                    sources=citations,
                    waiting_on_user_id=recipient,
                    waiting_since=since,
                    actions=actions,
                )
            )
        return PaginatedResponse(
            data=data,
            meta=PaginationInfo(
                page=page, limit=limit, total_count=len(found), total_pages=(len(found) + limit - 1) // limit
            ),
        )

    return router
