"""Company Attention reads. The list and its badges select the same saved decisions."""

from collections import Counter
from typing import Any, Dict, List, Literal, Optional, Tuple, get_args

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ValidationError, field_validator

from agno.company.attention import DecisionKind, _web_link, decision_kind
from agno.company.execution import _call, _executor, _ExecutorAuthorization
from agno.company.findings import _acknowledgement_refusal
from agno.db.schemas.service_accounts import SERVICE_ACCOUNT_PRINCIPAL_PREFIX
from agno.db.schemas.tasks import task_run_id, task_waiting_since
from agno.os.auth import INTERNAL_SCHEDULER_USER_ID, get_authentication_dependency
from agno.os.authz.run_context import request_authorization
from agno.os.middleware.jwt import is_reserved_principal
from agno.os.routers.run_permissions import _require_endpoint_permission
from agno.os.schema import PaginatedResponse, PaginationInfo

AttentionKind = Literal[DecisionKind, "finding"]
RecordType = Literal["project", "task", "finding"]


class AttentionAction(BaseModel):
    name: Literal["open", "answer", "acknowledge"]
    label: str
    attempt: Optional[int] = None


CreatorType = Literal["user", "routine", "agent", "team", "schedule", "service_account", "unknown"]


class AttentionCreator(BaseModel):
    type: CreatorType
    id: Optional[str] = None


def _created_by(row: Dict[str, Any]) -> AttentionCreator:
    if row.get("origin") == "routine" or row.get("routine_id"):
        return AttentionCreator(type="routine", id=row.get("routine_id"))
    if "finding" in row:
        if row.get("agent_id"):
            return AttentionCreator(type="agent", id=row["agent_id"])
        if row.get("team_id"):
            return AttentionCreator(type="team", id=row["team_id"])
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
    """A Source cited in a Task or Finding."""

    source_id: str
    type: Optional[str] = None
    reference: Optional[str] = None
    link: Optional[str] = None

    _filter_link = field_validator("link", mode="before")(_web_link)


class AttentionItem(BaseModel):
    kind: AttentionKind
    record_type: RecordType
    record_id: str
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
    by_kind: Dict[AttentionKind, int]


async def _allowed(authority, resource, action):
    try:
        if authority is not None:
            await authority.arequire(resource, action)
        return True
    except PermissionError:
        return False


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
        project_id: Optional[str] = None,
        kind: Optional[AttentionKind] = None,
        record_type: Optional[RecordType] = None,
    ):
        authority = request_authorization(request)
        tasks = await _allowed(authority, "tasks", "read")
        projects = await _allowed(authority, "projects", "read")
        findings = await _allowed(authority, "findings", "read")
        if not (tasks or projects or findings):
            raise HTTPException(403, "Attention requires tasks:read, projects:read or findings:read")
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
            rows = []
            if (tasks or projects) and kind != "finding":
                rows = await _call(
                    agent_os._company_db, "get_attention_candidates", projects=projects, tasks=tasks, goal_id=goal_id
                )
            if findings and view != "me" and kind in (None, "finding"):
                try:
                    pending, _ = await _call(
                        agent_os._company_db, "get_findings", goal_id=goal_id, pending_only=True, limit=None
                    )
                    rows.extend(pending)
                except NotImplementedError:
                    # Older adapters can still serve Task and Project decisions.
                    if kind == "finding" or not (tasks or projects):
                        raise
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
            decision = "finding" if "finding" in row else decision_kind(row, project)
            if decision is None or (kind is not None and kind != decision):
                continue
            if record_type is not None and record_type != (
                "finding" if decision == "finding" else "project" if project else "task"
            ):
                continue
            if project_id is not None and (row["id"] if project else row.get("project_id")) != project_id:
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
            since = row["created_at"] if decision == "finding" else task_waiting_since(row)
            found.append((decision, row, attempt, since, creator, recipient))
        return found

    @router.get("/attention/counts", response_model=AttentionCounts)
    async def counts(found=Depends(decisions)) -> AttentionCounts:
        totals = Counter(entry[0] for entry in found)
        return AttentionCounts(total_count=len(found), by_kind={kind: totals[kind] for kind in get_args(AttentionKind)})

    @router.get("/attention/items", response_model=PaginatedResponse[AttentionItem])
    async def items(
        request: Request,
        page: int = Query(1, ge=1),
        limit: int = Query(20, ge=1, le=1000),
        sort_order: Literal["asc", "desc"] = Query(
            "asc", description="Order by waiting_since; asc lists the longest wait first."
        ),
        found=Depends(decisions),
    ) -> PaginatedResponse[AttentionItem]:
        found.sort(
            key=lambda entry: (entry[3], entry[0] == "project_proposed", entry[1]["id"]), reverse=sort_order == "desc"
        )
        data = []
        authority = request_authorization(request)
        can_write = not isinstance(authority, _ExecutorAuthorization) and await _allowed(authority, "tasks", "write")
        can_acknowledge = _acknowledgement_refusal(authority) is None and await _allowed(authority, "findings", "write")
        can_read_sources = await _allowed(authority, "sources", "read")
        # Tasks and Findings can cite the same Source many times on one page.
        known: Dict[str, Dict[str, Any]] = {}

        async def sources(row: Dict[str, Any]) -> List[AttentionSource]:
            if "finding" in row:
                # Findings readers can see the citations independently of Source access.
                evidence = row["evidence"] or []
            else:
                # A person can write evidence on their own Task by hand.
                if not can_read_sources or row.get("origin") != "routine":
                    return []
                task = await _call(agent_os._company_db, "get_task", row["id"]) or {}
                evidence = task.get("evidence") or []
            found_sources = []
            for record in evidence:
                try:
                    source = AttentionSource.model_validate(record)
                except ValidationError:
                    continue
                found_sources.append(source)
                if not can_read_sources:
                    continue
                if source.source_id not in known:
                    known[source.source_id] = (
                        await _call(agent_os._company_db, "get_source", source.source_id, include_deleted=True) or {}
                    )
                saved = known[source.source_id]
                source.type, source.reference = saved.get("type"), saved.get("reference")
            return found_sources

        for kind, row, attempt, since, creator, recipient in found[(page - 1) * limit : page * limit]:
            project = kind == "project_proposed"
            result = row.get("result") or {}
            record_type: RecordType = "finding" if kind == "finding" else "project" if project else "task"
            actions = [AttentionAction(name="open", label="Open " + record_type.title())]
            if kind == "finding" and can_acknowledge:
                actions.append(AttentionAction(name="acknowledge", label="Acknowledge"))
            if kind == "needs_input" and can_write and await _can_answer(request, agent_os.registry, row, attempt):
                actions.append(
                    AttentionAction(name="answer", label="Answer and return to Ready", attempt=attempt["attempt"])
                )
            reason = (
                row.get("outcome") if project else row.get("brief") if kind == "proposed" else result.get("content")
            )
            title = row["name"] if project else row["title"]
            if kind == "finding":
                title = title or row["finding"][:255]
                reason = row["why_it_matters"] or row["finding"]
            if not isinstance(reason, str):
                reason = next(
                    (entry["reason"] for entry in reversed(row.get("transitions") or []) if entry.get("reason")), None
                )
            data.append(
                AttentionItem(
                    kind=kind,
                    record_type=record_type,
                    record_id=row["id"],
                    title=title,
                    project_id=row["id"] if project else row.get("project_id"),
                    goal_id=row.get("goal_id"),
                    question=result.get("needs_input") if kind == "needs_input" else None,
                    reason=reason,
                    created_by=creator,
                    sources=[] if project else await sources(row),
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
