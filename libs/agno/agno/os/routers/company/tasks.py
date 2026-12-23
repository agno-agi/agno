"""Collaborative Company task reads, edits and lifecycle transitions."""

import asyncio
from typing import Any, Dict, List, Literal, Optional, Union, get_args

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from agno.company.context import ContextRef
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
    TaskCreate,
    TaskResponse,
    TaskStatus,
    TaskTransition,
    TaskUpdate,
    delete_each,
    refuse_product_id,
)
from agno.os.routers.run_permissions import _require_endpoint_permission
from agno.os.schema import PaginatedResponse, PaginationInfo
from agno.os.settings import AgnoAPISettings
from agno.registry._reserved import MINI_AGENT_ID


def get_tasks_router(
    db: Optional[Union[BaseDb, AsyncBaseDb]], settings: AgnoAPISettings, registry: Any = None, *, agent_os: Any = None
) -> APIRouter:
    """Build Task routes using native async storage or off-thread sync calls."""
    router = APIRouter(
        prefix="/company",
        responses=MIGRATION_REQUIRED_RESPONSE,
        tags=["Tasks"],
        dependencies=[Depends(get_scoped_user_id), Depends(refuse_product_id)],
    )
    auth_dependency = get_authentication_dependency(settings)
    manager = (
        AsyncCompanyManager(db, registry=registry, _agent_os=agent_os)
        if isinstance(db, AsyncBaseDb)
        else CompanyManager(db, registry=registry, _agent_os=agent_os)
        if db is not None
        else None
    )

    async def _call(
        method: Literal[
            "create_task",
            "get_task",
            "list_tasks",
            "update_task",
            "archive_task",
            "delete_task",
            "restore_task",
            "transition_task",
            "change_task_context",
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
            from agno.company.sandbox import _task_response

            if method == "list_tasks":
                rows, total = result
                return [_task_response(row, registry) for row in rows], total
            return _task_response(result, registry) if isinstance(result, dict) else result
        except NotImplementedError:
            raise HTTPException(status_code=503, detail="Company tasks not supported by the configured database")
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            from agno.db.schemas.tasks import TASK_MOVE_REFUSAL

            conflict = (
                method in {"transition_task", "restore_task", "archive_task", "delete_task"}
                or str(exc) == "Accepted task scope requires a return to Backlog"
                or str(exc) in TASK_MOVE_REFUSAL.values()
            )
            raise HTTPException(status_code=409 if conflict else 422, detail=str(exc))

    async def _existing(task_id: str, include_deleted: bool = False) -> Dict[str, Any]:
        existing = await _call("get_task", task_id, user_id=None, include_deleted=include_deleted)
        if existing is None:
            raise HTTPException(status_code=404, detail="Task not found")
        return existing

    def _may_still_execute(task: Dict[str, Any]) -> bool:
        # A Task cancelled in chat leaves In progress before its run ends, with no saved result.
        from agno.company.execution import _pending_task_attempt

        return bool(task.get("job_id")) and not task.get("result") and _pending_task_attempt(task) is None

    def _last_run(task: Dict[str, Any], ticket: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        from agno.company.execution import _pending_task_attempt
        from agno.os.job_queue import ticket_status_to_api

        history = task.get("transitions") or []
        index = next((i for i in reversed(range(len(history))) if "attempt" in history[i]), None)
        if not task.get("job_id") or index is None:
            return None
        run = {
            "status": "PENDING",
            "triggered_at": history[index].get("created_at"),
            "run_id": task["job_id"],
            "session_id": task.get("session_id"),
            "attempt": history[index]["attempt"],
            "context_sent": history[index].get("context_sent") or [],
        }
        if ticket is not None and not task.get("result"):
            status = ticket_status_to_api(ticket["status"]) or ticket["status"].upper()
            # A pause also stamps the ticket's completed_at, though the run has not ended.
            completed_at = ticket.get("completed_at") if status in {"COMPLETED", "ERROR", "CANCELLED"} else None
            return {**run, "status": status, "completed_at": completed_at, "error": ticket.get("error")}
        if _pending_task_attempt(task) is not None:
            # The ticket is gone before the result was saved; recovery settles the attempt.
            return run
        result = task.get("result") or {}
        # Completion moves the Task to review at its end; a failed or withdrawn run saves no end time.
        following = history[index + 1 :]
        status = result.get("status") or "CANCELLED"
        return {
            **run,
            "status": status,
            "run_id": result.get("run_id") or task["job_id"],
            # The saved result decides the outcome; a retained ticket still has the run's end time.
            "completed_at": (ticket or {}).get("completed_at")
            or (following[0].get("created_at") if status == "COMPLETED" and following else None),
            "error": result.get("content") if status != "COMPLETED" else None,
        }

    async def _pending_approvals(task: Dict[str, Any], run_id: str) -> List[Dict[str, Any]]:
        """The approvals a paused run waits on, read from the run: a team's run waits on its members'
        approvals, and a workflow's run on those of its steps."""
        from agno.company.execution import _call as read
        from agno.company.execution import _task_run_database
        from agno.utils.log import log_warning

        try:
            # A Task's runs and their approvals can be stored in another database than the Company's.
            store = _task_run_database(agent_os, task) if agent_os is not None else db
            run = await read(store, "get_run", run_id, deserialize=False)
            data = (run or {}).get("run_data") or {}
            requirements = list(data.get("requirements") or [])
            for step in data.get("step_requirements") or []:
                requirements.extend(step.get("executor_requirements") or [])
            waiting: Dict[str, Dict[str, Any]] = {}
            for requirement in requirements:
                tool = requirement.get("tool_execution") or {}
                approval_id = tool.get("approval_id")
                if tool.get("approval_type") != "required" or not approval_id or approval_id in waiting:
                    continue
                approval = await read(store, "get_approval", approval_id)
                if approval is not None and approval.get("status") == "pending":
                    waiting[approval_id] = {
                        "id": approval_id,
                        "tool_names": (approval.get("context") or {}).get("tool_names") or [],
                        "pause_type": approval.get("pause_type"),
                        "created_at": approval.get("created_at"),
                    }
            return list(waiting.values())
        except NotImplementedError:
            return []
        except Exception as exc:
            log_warning(f"Could not read the approvals Task {task.get('id')} waits on: {exc}")
            return []

    async def task_responses(request: Request, tasks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        from agno.company.execution import _pending_task_attempt
        from agno.db.schemas.tasks import TASK_TRANSITIONS, task_transition_blocker
        from agno.job_queue.session import HOLDING_STATUSES

        def reads_ticket(task: Dict[str, Any]) -> bool:
            # A live attempt is only on its ticket, and a failed or cancelled one keeps its end time there.
            # A withdrawn attempt saved no result, so its stale ticket is never read.
            result = task.get("result") or {}
            ended = result.get("run_id") == task.get("job_id") and result.get("status") in {"ERROR", "CANCELLED"}
            return _pending_task_attempt(task) is not None or ended

        def checks_withdrawn(task: Dict[str, Any]) -> bool:
            # A withdrawn queued ticket stays live until the worker refuses it, and blocks the next start.
            return task["status"] in {"backlog", "ready"} and bool(task.get("job_id"))

        # One lookup covers the page; a ticket removed by retention leaves the saved result.
        queue = getattr(request.app.state, "queue_worker", None)
        sessions = list(
            {
                task["session_id"]
                for task in tasks
                if reads_ticket(task) or checks_withdrawn(task) or _may_still_execute(task)
            }
        )
        tickets: Optional[Dict[str, Dict[str, Any]]] = {}
        if queue is not None and sessions:
            # Grow a single page instead of offset paging a changing ticket set.
            limit = 100
            while True:
                try:
                    jobs, total = await queue.store.list_jobs(session_id=sessions, limit=limit, raise_on_error=True)
                except Exception:
                    tickets = None
                    break
                if total <= len(jobs):
                    tickets = {job["id"]: job for job in jobs}
                    break
                limit = max(limit * 2, total)
        rows = []
        for task in tasks:
            ticket = tickets.get(task["job_id"]) if tickets is not None and reads_ticket(task) else None
            # An unread ticket must not report a held Task as movable.
            unverified = tickets is None and _pending_task_attempt(task) is not None
            holding = ticket is not None and ticket["status"] in HOLDING_STATUSES
            previous_ticket = tickets.get(task["job_id"]) if tickets is not None and _may_still_execute(task) else None
            previous_holding = previous_ticket is not None and previous_ticket["status"] in HOLDING_STATUSES
            options = []
            for target in get_args(TaskStatus) if task.get("deleted_at") is None else ():
                if target != "in_progress" and target not in TASK_TRANSITIONS[task["status"]]:
                    continue
                reason = task_transition_blocker(task, target, run_holding=holding)
                if target == "in_progress" and task["status"] == "backlog":
                    # A direct start accepts a Backlog Task when the request names its executor.
                    reason = None
                elif (
                    target == "in_progress" and ticket is not None and ticket["status"] in {"queued", *HOLDING_STATUSES}
                ):
                    # Starting again would only return the run that is already going.
                    reason = "A run is already in progress"
                if target == "in_progress" and reason is None and checks_withdrawn(task):
                    if tickets is None:
                        reason = "Could not verify the Task run; retry the request"
                    elif task["job_id"] in tickets and tickets[task["job_id"]]["status"] not in {
                        "failed",
                        "cancelled",
                        "completed",
                    }:
                        reason = "The previous Task run is still active"
                if target in {"in_review", "done"} and reason is None and _may_still_execute(task):
                    if tickets is None:
                        reason = "Could not verify the Task run; retry the request"
                    elif previous_holding:
                        reason = "The previous Task run is still active"
                if reason is None and unverified:
                    reason = "Could not verify the Task run; retry the request"
                options.append(
                    {
                        "target": target,
                        "allowed": reason is None,
                        "reason": reason,
                        "starts_run": target == "in_progress",
                    }
                )
            last_run = _last_run(task, previous_ticket if previous_holding else ticket)
            paused = last_run["run_id"] if last_run is not None and last_run["status"] == "PAUSED" else None
            rows.append(
                {
                    **task,
                    "last_run": last_run,
                    "pending_approvals": await _pending_approvals(task, paused) if paused else [],
                    "allowed_transitions": options,
                }
            )
        return rows

    async def task_response(request: Request, task: Dict[str, Any]) -> Dict[str, Any]:
        return (await task_responses(request, [task]))[0]

    @router.get("/tasks", response_model=PaginatedResponse[TaskResponse])
    async def list_tasks(
        request: Request,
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
        status: Optional[TaskStatus] = Query(None),
        project_id: Optional[str] = Query(None),
        routine_id: Optional[str] = Query(None, description="Tasks proposed by this Routine across its runs."),
        failed: Optional[bool] = Query(None),
        needs_input: Optional[bool] = Query(
            None, description="true lists only Tasks in review whose run ended with a question for a person"
        ),
        _: bool = Depends(auth_dependency),
    ) -> PaginatedResponse[TaskResponse]:
        include_deleted, deleted_only = archive_filter(show, include_deleted)
        rows, total = await _call(
            "list_tasks",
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
            project_id=project_id,
            routine_id=routine_id,
            failed=failed,
            needs_input=needs_input,
        )
        return PaginatedResponse(
            data=[TaskResponse(**row) for row in await task_responses(request, rows)],
            meta=PaginationInfo(page=page, limit=limit, total_count=total, total_pages=(total + limit - 1) // limit),
        )

    async def _require_accept(request: Request, executor_type: Optional[str], executor_id: Optional[str]) -> None:
        assert executor_type is not None  # Validated by TaskCreate and TaskTransition.
        resource = {"agent": "agents", "team": "teams", "workflow": "workflows"}[executor_type]
        await _require_endpoint_permission(request, f"/{resource}/{executor_id}/runs", "POST", action="accept")

    async def _require_readable(request: Request, refs: Optional[List[ContextRef]]) -> None:
        """Attaching a reference asks for the permission that reads it, as the wiki and file routes do."""
        from agno.company.context import read_permissions
        from agno.os.authz.run_context import request_authorization

        authority = request_authorization(request)
        if authority is None:
            return
        for resource, action in read_permissions(refs):
            try:
                await authority.arequire(resource, action)
            except PermissionError as exc:
                raise HTTPException(status_code=403, detail=str(exc))

    @router.post("/tasks", response_model=TaskResponse, status_code=201)
    async def create_task(body: TaskCreate, request: Request, _: bool = Depends(auth_dependency)) -> Dict[str, Any]:
        if body.status == "ready":
            await _require_accept(request, body.executor_type, body.executor_id)
        await _require_readable(request, body.context)
        task = await _call(
            "create_task",
            **body.model_dump(),
            user_id=resolve_run_user_id(request),
            accepted_by=getattr(request.state, "user_id", None),
        )
        return await task_response(request, task)

    @router.get("/tasks/{task_id}", response_model=TaskResponse)
    async def get_task(
        task_id: str, request: Request, include_deleted: bool = Query(False), _: bool = Depends(auth_dependency)
    ) -> Dict[str, Any]:
        task = await _call("get_task", task_id, user_id=None, include_deleted=include_deleted)
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found")
        return await task_response(request, task)

    @router.patch("/tasks/{task_id}", response_model=TaskResponse)
    async def update_task(
        task_id: str, body: TaskUpdate, request: Request, _: bool = Depends(auth_dependency)
    ) -> Dict[str, Any]:
        existing = await _existing(task_id)
        fields = body.model_dump(exclude_unset=True)
        if not fields:
            return await task_response(request, existing)
        task = await _call(
            "update_task", task_id, user_id=None, moved_by=getattr(request.state, "user_id", None), **fields
        )
        if task is None:
            raise HTTPException(status_code=409, detail="Task changed while updating")
        return await task_response(request, task)

    async def _context_open(task_id: str) -> None:
        existing = await _existing(task_id)
        if existing["status"] in {"done", "cancelled"}:
            raise HTTPException(status_code=409, detail=f"The context of a {existing['status']} Task cannot change")

    @router.post("/tasks/{task_id}/context", response_model=TaskResponse)
    async def add_task_context(
        task_id: str, body: ContextRef, request: Request, _: bool = Depends(auth_dependency)
    ) -> Dict[str, Any]:
        """Attach one reference to a Task. Its run is given what the reference names when it starts."""
        await _context_open(task_id)
        await _require_readable(request, [body])
        task = await _call("change_task_context", task_id, add=[body], user_id=resolve_run_user_id(request))
        return await task_response(request, task)

    @router.delete("/tasks/{task_id}/context/{entry_id}", response_model=TaskResponse)
    async def remove_task_context(
        task_id: str, entry_id: str, request: Request, _: bool = Depends(auth_dependency)
    ) -> Dict[str, Any]:
        """Remove one entry from a Task's context by its id."""
        await _context_open(task_id)
        task = await _call("change_task_context", task_id, remove=[entry_id])
        return await task_response(request, task)

    async def _remove(method: Literal["archive_task", "delete_task"], task_id: str) -> None:
        """Archive the Task, or delete it for good. An archived Task can still be deleted."""
        await _existing(task_id, include_deleted=method == "delete_task")
        if not await _call(method, task_id):
            raise HTTPException(status_code=404, detail="Task not found")

    @router.post("/tasks/{task_id}/archive", response_model=TaskResponse)
    async def archive_task(task_id: str, request: Request, _: bool = Depends(auth_dependency)) -> Dict[str, Any]:
        await _remove("archive_task", task_id)
        return await task_response(request, await _existing(task_id, include_deleted=True))

    @router.post("/tasks/archive", response_model=BulkDeleteResponse)
    async def archive_tasks(body: BulkDelete, _: bool = Depends(auth_dependency)) -> BulkDeleteResponse:
        return await delete_each(body.ids, lambda task_id: _remove("archive_task", task_id), success=200)

    @router.delete("/tasks/{task_id}", status_code=204)
    async def delete_task(task_id: str, _: bool = Depends(auth_dependency)) -> None:
        await _remove("delete_task", task_id)

    @router.delete("/tasks", response_model=BulkDeleteResponse)
    async def delete_tasks(body: BulkDelete, _: bool = Depends(auth_dependency)) -> BulkDeleteResponse:
        return await delete_each(body.ids, lambda task_id: _remove("delete_task", task_id))

    @router.post("/tasks/{task_id}/restore", response_model=TaskResponse)
    async def restore_task(task_id: str, request: Request, _: bool = Depends(auth_dependency)) -> Dict[str, Any]:
        existing = await _existing(task_id, include_deleted=True)
        if existing.get("deleted_at") is None:
            raise HTTPException(status_code=409, detail="Task is not archived")
        task = await _call("restore_task", task_id, user_id=None)
        if task is None:
            raise HTTPException(status_code=409, detail="Task is not archived")
        return await task_response(request, task)

    @router.post("/tasks/{task_id}/transitions", response_model=TaskResponse)
    async def transition_task(
        task_id: str, body: TaskTransition, request: Request, _: bool = Depends(auth_dependency)
    ) -> Dict[str, Any]:
        existing = await _existing(task_id)
        if body.target == "in_progress":
            detail = f"Start a run with POST /company/tasks/{task_id}/runs to enter In progress"
            # Runs start only on accepted work, so other stages go through Ready first.
            if existing["status"] not in {"ready", "in_progress", "in_review"}:
                detail = f"Move the Task to Ready, then start a run with POST /company/tasks/{task_id}/runs to enter In progress"
            raise HTTPException(status_code=409, detail=detail)
        from agno.company.execution import _pending_task_attempt
        from agno.db.schemas.tasks import (
            task_attempt,
            task_needs_input,
            task_run_id,
            task_transition_blocker,
            task_worker,
        )
        from agno.job_queue.session import HOLDING_STATUSES

        bound: Dict[str, Any] = {}
        if body.attempt is not None:
            # An answer to an earlier attempt's question must not reach the question a later attempt asked.
            if task_attempt(existing) != body.attempt:
                on = task_attempt(existing)
                now = f"is on attempt {on}" if on else "has not run"
                raise HTTPException(
                    status_code=409,
                    detail=f"This answers attempt {body.attempt} of the Task, which {now}. Read the Task again.",
                )
            bound = {"expected_status": existing["status"], "expected_job_id": task_run_id(task_id, body.attempt)}
            if body.target == "ready" and (existing.get("result") or {}).get("needs_input"):
                if task_needs_input(existing) is None:
                    raise HTTPException(409, "This Task is no longer waiting for an answer. Read the Task again.")
                # An answer and a board move can return the same run to review while this request waits.
                bound["expected_transitions"] = existing["transitions"]
        elif body.target == "ready":
            # A return to Ready is written only while the Task holds the status and the run this request read.
            bound = {"expected_status": existing["status"], "expected_job_id": existing.get("job_id")}

        # A queued attempt is withdrawn by the move; an executing or paused one must be cancelled first.
        queue = getattr(request.app.state, "queue_worker", None)
        pending = _pending_task_attempt(existing) is not None
        # A Task that left In progress in chat is not closed while its run still executes.
        closing = body.target in {"in_review", "done"} and _may_still_execute(existing)
        if (pending or closing) and queue is not None:
            try:
                # A failed lookup must not read as "no ticket" and let the move leave an executing run.
                try:
                    job = await queue.store.get_job(existing["job_id"], strict=True)
                except TypeError:
                    job = await queue.store.get_job(existing["job_id"])
            except Exception:
                raise HTTPException(status_code=503, detail="Could not verify the Task run; retry the request")
            if job is not None and job["status"] in HOLDING_STATUSES:
                if not pending:
                    raise HTTPException(status_code=409, detail="The previous Task run is still active")
                raise HTTPException(
                    status_code=409, detail=task_transition_blocker(existing, body.target, run_holding=True)
                )
        if body.target == "ready":
            if body.executor_type is None:
                # No executor named: the Task keeps its own. A Task that has none runs on Mini Agent.
                stored = existing.get("executor_type"), existing.get("executor_id")
                body.executor_type, body.executor_id = stored if all(stored) else ("agent", MINI_AGENT_ID)
            asked = task_needs_input(existing)
            answers = task_worker(existing) in (None, (body.executor_type, body.executor_id))
            if asked is not None and answers and body.attempt is None:
                # The reason of this move is recorded as the answer, so the caller names the attempt it read.
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"This Task needs input: attempt {asked['attempt']} asked a question, and this reason is "
                        "recorded as its answer. Read the Task again and send the attempt it shows."
                    ),
                )
            await _require_accept(request, body.executor_type, body.executor_id)
        record = await _call(
            "transition_task",
            task_id=task_id,
            **body.model_dump(exclude={"attempt"}),
            **bound,
            user_id=None,
            accepted_by=getattr(request.state, "user_id", None),
        )
        if record is None:
            raise HTTPException(status_code=409, detail="Task changed while transitioning")
        return await task_response(request, record)

    return router
