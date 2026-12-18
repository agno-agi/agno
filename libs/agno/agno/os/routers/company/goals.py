"""Goal CRUD routes for the opt-in Company domain.

Goals are company-wide records: every caller with the read scope sees every
Goal, and every caller with the write or delete scope may change any Goal.
User isolation does not apply; ``user_id`` records the creator for attribution.
"""

import asyncio
from typing import Any, Dict, Literal, Optional, Union

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from agno.company.findings import _afilter_finding_counts
from agno.company.manager import AsyncCompanyManager, CompanyManager
from agno.db.base import AsyncBaseDb, BaseDb
from agno.os.auth import get_authentication_dependency
from agno.os.middleware.user_scope import get_scoped_user_id, resolve_run_user_id
from agno.os.routers.company.schema import (
    ArchiveFilter,
    archive_filter,
    MIGRATION_REQUIRED_RESPONSE,
    BulkDelete,
    BulkDeleteResponse,
    GoalCreate,
    GoalResponse,
    GoalUpdate,
    active_tasks_refusal,
    delete_each,
)
from agno.os.schema import PaginatedResponse, PaginationInfo
from agno.os.settings import AgnoAPISettings
from agno.run.authorization import current_authorization


def get_goals_router(
    db: Optional[Union[BaseDb, AsyncBaseDb]], settings: AgnoAPISettings, schedule_db: Any = None
) -> APIRouter:
    """Build Goal routes using native async storage or off-thread sync calls.

    Archiving a Goal archives its Routines in schedule_db, which defaults to db. Restoring it restores them.
    Deleting a Goal removes them.
    """
    router = APIRouter(
        prefix="/company",
        responses=MIGRATION_REQUIRED_RESPONSE,
        tags=["Goals"],
        dependencies=[Depends(get_scoped_user_id)],
    )
    auth_dependency = get_authentication_dependency(settings)
    manager = (
        AsyncCompanyManager(db, schedule_db=schedule_db)
        if isinstance(db, AsyncBaseDb)
        else CompanyManager(db, schedule_db=schedule_db)
        if db is not None
        else None
    )

    async def _call(
        method: Literal["create", "get", "list", "update", "archive", "delete", "restore"],
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        if manager is None:
            raise HTTPException(status_code=503, detail="Company requires a database")
        try:
            fn = getattr(manager, method)
            if isinstance(manager, AsyncCompanyManager):
                result = await fn(*args, **kwargs)
            else:
                result = await asyncio.to_thread(fn, *args, **kwargs)
            if method == "list":
                await _afilter_finding_counts(result[0], current_authorization())
            elif method == "get" and result is not None:
                await _afilter_finding_counts([result], current_authorization())
            elif result is not None and method in {"create", "update", "restore"}:
                result = await _call("get", result["id"], include_deleted=True)
            return result
        except NotImplementedError:
            raise HTTPException(status_code=503, detail="Company goals not supported by the configured database")
        except ValueError as exc:
            raise HTTPException(
                status_code=409 if method in {"archive", "delete"} else 422,
                detail=exc.args[0] if exc.args else str(exc),
            )

    async def _existing(goal_id: str, include_deleted: bool = False) -> Dict[str, Any]:
        existing = await _call("get", goal_id, user_id=None, include_deleted=include_deleted)
        if existing is None:
            raise HTTPException(status_code=404, detail="Goal not found")
        return existing

    @router.get("/goals", response_model=PaginatedResponse[GoalResponse])
    async def list_goals(
        limit: int = Query(20, ge=1, le=1000),
        page: int = Query(1, ge=1),
        include_deleted: bool = Query(False),
        show: Optional[ArchiveFilter] = Query(None, description="active (default), archived or all"),
        sort_by: Literal["created_at", "updated_at"] = Query("created_at"),
        sort_order: Literal["asc", "desc"] = Query("desc"),
        _: bool = Depends(auth_dependency),
    ) -> PaginatedResponse[GoalResponse]:
        include_deleted, deleted_only = archive_filter(show, include_deleted)
        rows, total = await _call(
            "list",
            user_id=None,
            limit=limit,
            page=page,
            include_deleted=include_deleted,
            deleted_only=deleted_only,
            sort_by=sort_by,
            sort_order=sort_order,
        )
        return PaginatedResponse(
            data=[GoalResponse(**row) for row in rows],
            meta=PaginationInfo(page=page, limit=limit, total_count=total, total_pages=(total + limit - 1) // limit),
        )

    @router.post("/goals", response_model=GoalResponse, status_code=201)
    async def create_goal(body: GoalCreate, request: Request, _: bool = Depends(auth_dependency)) -> Dict[str, Any]:
        return await _call("create", **body.model_dump(), user_id=resolve_run_user_id(request))

    @router.get("/goals/{goal_id}", response_model=GoalResponse)
    async def get_goal(
        goal_id: str, include_deleted: bool = Query(False), _: bool = Depends(auth_dependency)
    ) -> Dict[str, Any]:
        goal = await _call("get", goal_id, user_id=None, include_deleted=include_deleted)
        if goal is None:
            raise HTTPException(status_code=404, detail="Goal not found")
        return goal

    @router.patch("/goals/{goal_id}", response_model=GoalResponse)
    async def update_goal(goal_id: str, body: GoalUpdate, _: bool = Depends(auth_dependency)) -> Dict[str, Any]:
        existing = await _existing(goal_id)
        fields = body.model_dump(exclude_unset=True)
        if not fields:
            return existing
        goal = await _call("update", goal_id, user_id=None, **fields)
        if goal is None:
            raise HTTPException(status_code=404, detail="Goal not found")
        return goal

    async def _remove(method: Literal["archive", "delete"], goal_id: str) -> None:
        """Archive the Goal, or delete it for good. An archived Goal can still be deleted."""
        await _existing(goal_id, include_deleted=method == "delete")
        if not await _call(method, goal_id):
            raise HTTPException(status_code=404, detail="Goal not found")

    @router.post("/goals/{goal_id}/archive", response_model=GoalResponse)
    async def archive_goal(goal_id: str, _: bool = Depends(auth_dependency)) -> Any:
        try:
            await _remove("archive", goal_id)
        except HTTPException as exc:
            return active_tasks_refusal(exc)
        return await _call("get", goal_id, include_deleted=True)

    @router.post("/goals/archive", response_model=BulkDeleteResponse)
    async def archive_goals(body: BulkDelete, _: bool = Depends(auth_dependency)) -> BulkDeleteResponse:
        return await delete_each(body.ids, lambda goal_id: _remove("archive", goal_id), success=200)

    @router.delete("/goals/{goal_id}", status_code=204)
    async def delete_goal(goal_id: str, _: bool = Depends(auth_dependency)) -> Response:
        try:
            await _remove("delete", goal_id)
        except HTTPException as exc:
            return active_tasks_refusal(exc)
        return Response(status_code=204)

    @router.delete("/goals", response_model=BulkDeleteResponse)
    async def delete_goals(body: BulkDelete, _: bool = Depends(auth_dependency)) -> BulkDeleteResponse:
        return await delete_each(body.ids, lambda goal_id: _remove("delete", goal_id))

    @router.post("/goals/{goal_id}/restore", response_model=GoalResponse)
    async def restore_goal(goal_id: str, _: bool = Depends(auth_dependency)) -> Dict[str, Any]:
        existing = await _existing(goal_id, include_deleted=True)
        if existing.get("deleted_at") is None:
            raise HTTPException(status_code=409, detail="Goal is not archived")
        goal = await _call("restore", goal_id, user_id=None)
        if goal is None:
            raise HTTPException(status_code=409, detail="Goal is not archived")
        return goal

    return router
