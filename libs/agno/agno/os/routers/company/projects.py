"""Collaborative Company project reads, edits and lifecycle transitions."""

import asyncio
from typing import Any, Dict, Literal, Optional, Union

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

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
    ProjectCreate,
    ProjectResponse,
    ProjectStatus,
    ProjectTransition,
    ProjectUpdate,
    active_tasks_refusal,
    delete_each,
    refuse_product_id,
)
from agno.os.schema import PaginatedResponse, PaginationInfo
from agno.os.settings import AgnoAPISettings


def get_projects_router(db: Optional[Union[BaseDb, AsyncBaseDb]], settings: AgnoAPISettings) -> APIRouter:
    """Build Project routes using native async storage or off-thread sync calls."""
    router = APIRouter(
        prefix="/company",
        responses=MIGRATION_REQUIRED_RESPONSE,
        tags=["Projects"],
        dependencies=[Depends(get_scoped_user_id), Depends(refuse_product_id)],
    )
    auth_dependency = get_authentication_dependency(settings)
    manager = AsyncCompanyManager(db) if isinstance(db, AsyncBaseDb) else CompanyManager(db) if db is not None else None

    async def _call(
        method: Literal[
            "create_project",
            "get_project",
            "list_projects",
            "update_project",
            "archive_project",
            "delete_project",
            "restore_project",
            "transition_project",
        ],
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
            if result is not None and method in {
                "create_project",
                "update_project",
                "restore_project",
                "transition_project",
            }:
                result = await _call("get_project", result["id"], include_deleted=True)
            return result
        except NotImplementedError:
            raise HTTPException(status_code=503, detail="Company projects not supported by the configured database")
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except ValueError as exc:
            conflict = method in {
                "transition_project",
                "archive_project",
                "delete_project",
                "restore_project",
            }
            raise HTTPException(status_code=409 if conflict else 422, detail=exc.args[0] if exc.args else str(exc))

    async def _existing(project_id: str, include_deleted: bool = False) -> Dict[str, Any]:
        existing = await _call("get_project", project_id, user_id=None, include_deleted=include_deleted)
        if existing is None:
            raise HTTPException(status_code=404, detail="Project not found")
        return existing

    @router.get("/projects", response_model=PaginatedResponse[ProjectResponse])
    async def list_projects(
        limit: int = Query(20, ge=1, le=1000),
        page: int = Query(1, ge=1),
        include_deleted: bool = Query(False),
        show: Optional[ArchiveFilter] = Query(None, description="active (default), archived or all"),
        sort_by: Literal["created_at", "updated_at"] = Query("created_at"),
        sort_order: Literal["asc", "desc"] = Query("desc"),
        goal_id: Optional[str] = Query(None),
        has_goal: Optional[bool] = Query(
            None, description="false lists only records with no Goal, true only records with one"
        ),
        status: Optional[ProjectStatus] = Query(None),
        _: bool = Depends(auth_dependency),
    ) -> PaginatedResponse[ProjectResponse]:
        include_deleted, deleted_only = archive_filter(show, include_deleted)
        rows, total = await _call(
            "list_projects",
            user_id=None,
            limit=limit,
            page=page,
            include_deleted=include_deleted,
            deleted_only=deleted_only,
            sort_by=sort_by,
            sort_order=sort_order,
            goal_id=goal_id,
            has_goal=has_goal,
            status=status,
        )
        return PaginatedResponse(
            data=[ProjectResponse(**row) for row in rows],
            meta=PaginationInfo(page=page, limit=limit, total_count=total, total_pages=(total + limit - 1) // limit),
        )

    @router.post("/projects", response_model=ProjectResponse, status_code=201)
    async def create_project(
        body: ProjectCreate, request: Request, _: bool = Depends(auth_dependency)
    ) -> Dict[str, Any]:
        return await _call("create_project", **body.model_dump(), user_id=resolve_run_user_id(request))

    @router.get("/projects/{project_id}", response_model=ProjectResponse)
    async def get_project(
        project_id: str, include_deleted: bool = Query(False), _: bool = Depends(auth_dependency)
    ) -> Dict[str, Any]:
        project = await _call("get_project", project_id, user_id=None, include_deleted=include_deleted)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
        return project

    @router.patch("/projects/{project_id}", response_model=ProjectResponse)
    async def update_project(
        project_id: str, body: ProjectUpdate, _: bool = Depends(auth_dependency)
    ) -> Dict[str, Any]:
        existing = await _existing(project_id)
        fields = body.model_dump(exclude_unset=True)
        if not fields:
            return existing
        project = await _call("update_project", project_id, user_id=None, **fields)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
        return project

    async def _remove(method: Literal["archive_project", "delete_project"], project_id: str) -> None:
        """Archive the Project, or delete it for good. An archived Project can still be deleted."""
        await _existing(project_id, include_deleted=method == "delete_project")
        if not await _call(method, project_id):
            raise HTTPException(status_code=404, detail="Project not found")

    @router.post("/projects/{project_id}/archive", response_model=ProjectResponse)
    async def archive_project(project_id: str, _: bool = Depends(auth_dependency)) -> Any:
        try:
            await _remove("archive_project", project_id)
        except HTTPException as exc:
            return active_tasks_refusal(exc)
        return await _call("get_project", project_id, include_deleted=True)

    @router.post("/projects/archive", response_model=BulkDeleteResponse)
    async def archive_projects(body: BulkDelete, _: bool = Depends(auth_dependency)) -> BulkDeleteResponse:
        return await delete_each(body.ids, lambda project_id: _remove("archive_project", project_id), success=200)

    @router.delete("/projects/{project_id}", status_code=204)
    async def delete_project(project_id: str, _: bool = Depends(auth_dependency)) -> Response:
        try:
            await _remove("delete_project", project_id)
        except HTTPException as exc:
            return active_tasks_refusal(exc)
        return Response(status_code=204)

    @router.delete("/projects", response_model=BulkDeleteResponse)
    async def delete_projects(body: BulkDelete, _: bool = Depends(auth_dependency)) -> BulkDeleteResponse:
        return await delete_each(body.ids, lambda project_id: _remove("delete_project", project_id))

    @router.post("/projects/{project_id}/restore", response_model=ProjectResponse)
    async def restore_project(project_id: str, _: bool = Depends(auth_dependency)) -> Dict[str, Any]:
        existing = await _existing(project_id, include_deleted=True)
        if existing.get("deleted_at") is None:
            raise HTTPException(status_code=409, detail="Project is not archived")
        project = await _call("restore_project", project_id, user_id=None)
        if project is None:
            raise HTTPException(status_code=409, detail="Project is not archived")
        return project

    @router.post("/projects/{project_id}/transitions", response_model=ProjectResponse)
    async def transition_project(
        project_id: str, body: ProjectTransition, request: Request, _: bool = Depends(auth_dependency)
    ) -> Dict[str, Any]:
        await _existing(project_id)
        record = await _call(
            "transition_project",
            project_id=project_id,
            **body.model_dump(),
            user_id=None,
            accepted_by=getattr(request.state, "user_id", None),
        )
        if record is None:
            raise HTTPException(status_code=409, detail="Project changed while transitioning")
        return record

    return router
