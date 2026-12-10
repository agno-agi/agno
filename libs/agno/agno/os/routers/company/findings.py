"""Read and acknowledge the Findings on a Company Goal."""

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from agno.company.execution import _call, _ExecutorAuthorization
from agno.company.routines import _require_routine_goal
from agno.company.sources import aread_source
from agno.db.schemas.findings import Finding
from agno.os.auth import get_authentication_dependency
from agno.os.authz.run_context import request_authorization
from agno.os.middleware.jwt import is_reserved_principal
from agno.os.middleware.user_scope import resolve_run_user_id
from agno.os.schema import PaginatedResponse, PaginationInfo
from agno.run.authorization import _aallowed


async def _proposal_acknowledgement(request: Request, task: dict) -> dict:
    """Only acknowledge the linked Finding the caller saw and has permission to settle."""
    from agno.db.schemas.tasks import _finding_needs_approval

    if not _finding_needs_approval(task) or not getattr(request.state, "user_id", None):
        return {}
    authority = request_authorization(request)
    if getattr(request.state, "is_internal_service", False) or isinstance(authority, _ExecutorAuthorization):
        return {}
    for resource, action in (("goals", "read"), ("findings", "read"), ("findings", "write")):
        if not await _aallowed(authority, resource, action):
            return {}
    return {"acknowledge_finding_id": task["metadata"]["finding_id"]}


class Acknowledgement(BaseModel):
    user_id: Optional[str] = None


def get_findings_router(agent_os: Any) -> APIRouter:
    router = APIRouter(dependencies=[Depends(get_authentication_dependency(agent_os.settings))])

    async def read(method, *args):
        if agent_os._company_db is None:
            raise HTTPException(503, "Company requires a database")
        try:
            return await _call(agent_os._company_db, method, *args)
        except NotImplementedError as exc:
            raise HTTPException(503, str(exc)) from exc

    async def check_goal(request, goal_id):
        authority = request_authorization(request)
        try:
            if isinstance(authority, _ExecutorAuthorization):
                await authority.arequire("findings", "read")
                await authority.arequire("goals", "read")
            _require_routine_goal(goal_id, authority)
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc

    @router.get("/goals/{goal_id}/findings", response_model=PaginatedResponse[Finding])
    async def list_findings(
        goal_id: str, request: Request, page: int = Query(1, ge=1), limit: int = Query(20, ge=1, le=1000)
    ):
        await check_goal(request, goal_id)
        if await read("get_goal", goal_id) is None:
            raise HTTPException(404, "Goal not found")
        rows, total = await read("get_findings", goal_id, limit, page)
        if not await _aallowed(request_authorization(request), "sources", "read"):
            rows = [{**row, "evidence": []} for row in rows]
        return PaginatedResponse(
            data=rows,
            meta=PaginationInfo(page=page, limit=limit, total_count=total, total_pages=(total + limit - 1) // limit),
        )

    @router.get("/findings/{finding_id}", response_model=Finding)
    async def get_finding(finding_id: str, request: Request):
        finding = await read("get_finding", finding_id)
        if finding is None:
            raise HTTPException(404, "Finding not found")
        authority = request_authorization(request)
        await check_goal(request, finding["goal_id"])
        if not await _aallowed(authority, "sources", "read"):
            return {**finding, "evidence": []}
        return finding

    @router.get("/findings/{finding_id}/evidence/{index}", response_class=PlainTextResponse)
    async def open_evidence(finding_id: str, index: int, request: Request):
        authority = request_authorization(request)
        if isinstance(authority, _ExecutorAuthorization):
            try:
                await authority.arequire("sources", "read")
            except PermissionError as exc:
                raise HTTPException(403, str(exc)) from exc
        finding = await get_finding(finding_id, request)
        if not 0 <= index < len(finding["evidence"]):
            raise HTTPException(404, "Citation not found")
        item = finding["evidence"][index]
        source = await read("get_source", item["source_id"])
        if (
            not source
            or source["goal_id"] != finding["goal_id"]
            or source["type"] not in {"markdown", "git"}
            or not item["link"].startswith("file://")
        ):
            raise HTTPException(404, "Local citation not available")
        try:
            docs = await aread_source(source, finding["reported_by_run_id"], links=[item["link"]], fresh=True)
        except (ValueError, OSError) as exc:
            raise HTTPException(409, "The cited document is no longer available") from exc
        if len(docs) != 1 or docs[0]["link"] != item["link"] or docs[0]["content_hash"] != item["content_hash"]:
            raise HTTPException(409, "The cited document has changed since the Finding was reported")
        return PlainTextResponse(docs[0]["content"], headers={"X-Content-Type-Options": "nosniff"})

    @router.post("/findings/{finding_id}/acknowledge", response_model=Finding)
    async def acknowledge_finding(finding_id: str, request: Request, body: Optional[Acknowledgement] = None):
        authority = request_authorization(request)
        user_id = resolve_run_user_id(request, body.user_id if body and authority is None else None)
        if (
            isinstance(authority, _ExecutorAuthorization)
            or getattr(request.state, "is_internal_service", False)
            or not user_id
            or is_reserved_principal(user_id)
        ):
            raise HTTPException(403, "Acknowledging a Finding requires a person")
        finding = await read("acknowledge_finding", finding_id, user_id)
        if finding is None:
            raise HTTPException(404, "Finding not found")
        if not await _aallowed(authority, "sources", "read"):
            return {**finding, "evidence": []}
        return finding

    return router
