"""Company-wide discovery history and shared acknowledgement."""

from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from agno.company.execution import _call
from agno.company.findings import Finding, _acknowledgement_refusal
from agno.company.routines import _require_routine_goal
from agno.os.auth import get_authentication_dependency
from agno.os.authz.run_context import request_authorization
from agno.os.middleware.user_scope import resolve_run_user_id
from agno.os.schema import PaginatedResponse, PaginationInfo


def get_findings_router(agent_os: Any) -> APIRouter:
    router = APIRouter(dependencies=[Depends(get_authentication_dependency(agent_os.settings))])

    async def call(method, *args, **kwargs):
        if agent_os._company_db is None:
            raise HTTPException(503, "Company requires a database")
        try:
            result = await _call(agent_os._company_db, method, *args, **kwargs)
        except NotImplementedError as exc:
            raise HTTPException(503, str(exc)) from exc
        if result is None:
            raise HTTPException(404, "Goal not found" if method == "get_goal" else "Finding not found")
        return result

    def check_goal(request, goal_id):
        try:
            _require_routine_goal(goal_id, request_authorization(request), company_wide=goal_id is None)
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc

    @router.get("/findings", response_model=PaginatedResponse[Finding])
    @router.get("/goals/{goal_id}/findings", response_model=PaginatedResponse[Finding])
    async def list_findings(
        request: Request,
        goal_id: Optional[str] = None,
        routine_id: Optional[str] = Query(None, description="Findings reported by this Routine across its runs."),
        acknowledged: Optional[bool] = None,
        sort_order: Literal["asc", "desc"] = Query("desc", description="Order by when the Finding was reported."),
        page: int = Query(1, ge=1),
        limit: int = Query(20, ge=1, le=100),
    ):
        """Filter by Goal or Routine, or list company-wide Findings when neither is specified."""
        check_goal(request, goal_id)
        if goal_id is not None:
            await call("get_goal", goal_id)
        rows, total = await call(
            "get_findings",
            goal_id=goal_id,
            routine_id=routine_id,
            company_only=goal_id is None and routine_id is None,
            acknowledged=acknowledged,
            sort_order=sort_order,
            page=page,
            limit=limit,
        )
        return PaginatedResponse[Finding](
            data=rows,
            meta=PaginationInfo(page=page, limit=limit, total_count=total, total_pages=(total + limit - 1) // limit),
        )

    @router.get("/findings/{finding_id}", response_model=Finding)
    async def get_finding(request: Request, finding_id: str):
        row = await call("get_finding", finding_id)
        check_goal(request, row["goal_id"])
        return row

    @router.post("/findings/{finding_id}/acknowledge", response_model=Finding)
    async def acknowledge_finding(request: Request, finding_id: str):
        refusal = _acknowledgement_refusal(request_authorization(request))
        if refusal:
            raise HTTPException(403, refusal)
        row = await call("get_finding", finding_id)
        check_goal(request, row["goal_id"])
        return await call("acknowledge_finding", finding_id, resolve_run_user_id(request))

    @router.post("/findings/acknowledge")
    @router.post("/goals/{goal_id}/findings/acknowledge")
    async def acknowledge_goal_findings(request: Request, goal_id: Optional[str] = None):
        """Acknowledge all outstanding Findings in this scope, including delivered ones."""
        refusal = _acknowledgement_refusal(request_authorization(request))
        if refusal:
            raise HTTPException(403, refusal)
        check_goal(request, goal_id)
        if goal_id is not None:
            await call("get_goal", goal_id)
        count = await call("acknowledge_goal_findings", goal_id, resolve_run_user_id(request))
        return {"acknowledged": count}

    return router
