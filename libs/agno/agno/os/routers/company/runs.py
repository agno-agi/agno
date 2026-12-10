"""Task run routes: authorize, then enter the existing executor route and queue."""

import json
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple, Union
from urllib.parse import quote, unquote

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from starlette.responses import JSONResponse, Response

from agno.company.execution import (
    _call,
    _cancel_ticketless_pending_run,
    _executor,
    _pending_task_attempt,
    _prepare_task_session,
    _project_run_block,
    _reconcile_task_run,
    _reservation_owner,
    _reserve_task,
    _review_feedback,
    _task_input,
    _task_run_database,
    _task_session_owner,
    _task_submission,
    _task_transport,
    _TaskRunConflict,
    _TaskRunEnded,
    _TaskRunUnavailable,
)
from agno.company.manager import AsyncCompanyManager, CompanyManager
from agno.db.base import AsyncBaseDb, BaseDb
from agno.db.schemas.scheduler import COMPANY_TASK_METADATA_KEY
from agno.db.schemas.tasks import (
    NEEDS_INPUT_MEANING,
    TASK_STATUS_MEANING,
    task_needs_input,
    task_next_attempt,
    task_run_fields,
    task_run_id,
    task_sessions,
    task_waiting_since,
)
from agno.os.auth import get_authentication_dependency
from agno.os.job_queue import ticket_status_to_api, validate_seam_input
from agno.os.middleware.user_scope import get_scoped_user_id, resolve_run_user_id
from agno.os.routers.company.findings import _proposal_acknowledgement
from agno.os.routers.company.schema import MIGRATION_REQUIRED_RESPONSE, TaskRunCreate, refuse_product_id
from agno.os.routers.run_permissions import _require_endpoint_permission
from agno.os.schema import PaginatedResponse, PaginationInfo


@dataclass
class _StartCaller:
    """Who enters a Task run: an HTTP request, or a Super Agent tool acting for its user.

    Identity and authority are read only when needed, so a refusal surfaces in the same
    order whichever caller starts the run.
    """

    app: Any
    resolve_user: Callable[[], Optional[str]]
    authorization: Callable[[], Any]
    authorization_enabled: bool
    require_accept: Callable[[str], Awaitable[None]]
    # The conversation that asked for the run, recorded on its Task attempt.
    requested_from: Optional[Dict[str, Any]] = None

    @classmethod
    def from_request(cls, request: Request) -> "_StartCaller":
        from agno.os.authz.run_context import request_authorization

        async def require_accept(path: str) -> None:
            await _require_endpoint_permission(request, path, "POST", action="accept")

        return cls(
            app=request.app,
            resolve_user=lambda: resolve_run_user_id(request),
            authorization=lambda: request_authorization(request),
            authorization_enabled=getattr(request.state, "authorization_enabled", False),
            require_accept=require_accept,
        )

    @classmethod
    def for_authority(
        cls,
        app: Any,
        authority: Any,
        user_id: Optional[str],
        requested_from: Optional[Dict[str, Any]] = None,
    ) -> "_StartCaller":
        """A caller acting through a run's authority instead of an HTTP request, as a Super Agent tool does."""
        from dataclasses import replace

        from agno.db.schemas.scheduler import RUN_ENDPOINT_RE
        from agno.registry._reserved import RESERVED_MEMBER_IDS

        async def require_accept(path: str) -> None:
            # The same decision as the start route: manager specialists are never executors, and the
            # caller must be allowed to run the executor themselves.
            match = RUN_ENDPOINT_RE.match(path)
            if match is None or unquote(match.group(2)) in RESERVED_MEMBER_IDS:
                raise HTTPException(
                    409, "Manager specialists are internal. Select a registered agent, team or workflow."
                )
            if authority is not None:
                try:
                    await authority.arequire(match.group(1), "run", unquote(match.group(2)))
                except PermissionError as exc:
                    raise HTTPException(403, str(exc)) from exc

        # The executor route checks its own tools; it receives the grants, not the tool-call enforcement flag.
        forwarded = replace(authority, enforce_tools=False) if authority is not None else None
        return cls(
            app=app,
            resolve_user=lambda: user_id,
            authorization=lambda: forwarded,
            authorization_enabled=authority is not None,
            require_accept=require_accept,
            requested_from=requested_from,
        )


async def _run_route(
    source: Union[Request, _StartCaller],
    path: str,
    method: str,
    *,
    owner: Optional[str],
    form: Optional[Dict[str, str]] = None,
    key: Optional[str] = None,
    session_id: Optional[str] = None,
    run_metadata: Optional[Dict[str, Any]] = None,
) -> Response:
    """Enter the executor route with authorized actor grants and a separate session owner."""
    from agno.os.utils import enter_run_route

    caller = source if isinstance(source, _StartCaller) else _StartCaller.from_request(source)
    token = _task_transport.set((method, unquote(path), owner))
    try:
        response = await enter_run_route(
            caller.app,
            caller.authorization(),
            method,
            path,
            owner=owner,
            form=form,
            key=key,
            session_id=session_id,
            run_metadata=run_metadata,
        )
        return Response(response.content, status_code=response.status_code, media_type="application/json")
    finally:
        _task_transport.reset(token)


_STATUS_MEANING = TASK_STATUS_MEANING


def _task_state(value: Dict[str, Any], ticket: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """What a person needs to know about a Task now, from saved state only. Never waits on the worker."""
    from agno.os.job_queue import ticket_status_to_api

    attempts = [entry for entry in value.get("transitions") or [] if entry.get("attempt")]
    latest: Dict[str, Any] = attempts[-1] if attempts else {}
    state: Dict[str, Any] = {
        "task_id": value["id"],
        "title": value.get("title"),
        "status": value["status"],
        "meaning": _STATUS_MEANING.get(value["status"], value["status"]),
        "waiting_since": task_waiting_since(value),
        "executor": value.get("executor_id"),
        "attempt": latest.get("attempt"),
        "run_id": value.get("job_id"),
        "started_by": latest.get("started_by"),
        "requested_from": latest.get("requested_from"),
    }
    if latest.get("context_sent"):
        # What the latest attempt was shown of the Task's context, with the version of each entry.
        state["context_sent"] = latest["context_sent"]
    feedback = _review_feedback(value)
    if feedback:
        # A reviewer sent the Task back; the next attempt acts on this.
        state["review_feedback"] = feedback
    if ticket is not None:
        state["run_status"] = ticket_status_to_api(ticket["status"])
        if ticket["status"] == "paused":
            state["waiting_on"] = "A person must approve or answer the paused run before it continues."
    result = value.get("result") or {}
    if result and result.get("run_id") == value.get("job_id"):
        content = result.get("content")
        state["run_status"] = result.get("status") or state.get("run_status")
        # The whole saved result. A caller that shows part of it says so.
        state["result"] = {"content": content}
        if result.get("invoked"):
            state["invoked"] = result["invoked"]
        if value["status"] == "in_review" and result.get("status") in ("ERROR", "CANCELLED"):
            # The run did not finish the work. The Task waits for a person to retry it or close it.
            state["meaning"] = "its run failed or was cancelled, waiting for a person"
        asked = task_needs_input(value)
        if asked is not None:
            # The run ended to ask a person. Their answer starts the next attempt.
            state["meaning"] = NEEDS_INPUT_MEANING
            state["needs_input"] = asked
    return state


def _named_task(run: Dict[str, Any]) -> Optional[str]:
    """The Task a stored attempt says it is an attempt of, from its metadata or else its input."""
    data = run.get("run_data") or {}
    named = (data.get("metadata") or {}).get(COMPANY_TASK_METADATA_KEY)
    if not isinstance(named, str):
        sent = data.get("input")
        content = sent.get("input_content") if isinstance(sent, dict) else sent
        # An executor with an input schema stores the Task input as an object, any other as text.
        try:
            payload = json.loads(content) if isinstance(content, str) else content
        except ValueError:
            payload = None
        context = payload.get("execution_context") if isinstance(payload, dict) else None
        named = context.get("task_id") if isinstance(context, dict) else None
    return named if isinstance(named, str) and named else None


class _TaskStarter:
    """Start accepted Task runs through the executor route, for the HTTP API and the Super Agent alike."""

    def __init__(self, os: Any):
        self.os = os
        self.db = os._company_db
        db = self.db
        self.manager = (
            AsyncCompanyManager(db, os.registry, schedule_db=os.db)
            if isinstance(db, AsyncBaseDb)
            else CompanyManager(db, os.registry, schedule_db=os.db)
            if db
            else None
        )

    async def task(self, task_id: str) -> Dict[str, Any]:
        if self.db is None:
            raise HTTPException(503, "Company requires a database")
        try:
            value = await _call(self.db, "get_task", task_id)
        except NotImplementedError:
            raise HTTPException(503, "Company execution is not supported by the configured database")
        if value is None:
            raise HTTPException(404, "Task not found")
        return value

    def executor(self, value: Dict[str, Any]):
        try:
            return _executor(self.os.registry, value["executor_type"], value["executor_id"])
        except ValueError as exc:
            raise HTTPException(409, str(exc))

    def worker(self, app: Any):
        queue = getattr(app.state, "queue_worker", None)
        if queue is None:
            raise HTTPException(503, "Company execution requires the durable queue")
        return queue

    def endpoint(self, value: Dict[str, Any]):
        resource = {"agent": "agents", "team": "teams", "workflow": "workflows"}[value["executor_type"]]
        return f"/{resource}/{quote(value['executor_id'], safe='')}/runs"

    def run_database(self, value: Dict[str, Any]):
        try:
            store = _task_run_database(self.os, value)
            if store is None:
                raise _TaskRunUnavailable("Task run database is unavailable")
            return store
        except ValueError as exc:
            raise HTTPException(503, str(exc)) from exc

    def executor_database(self, value: Dict[str, Any], component: Any):
        run_db = getattr(component, "db", None)
        if run_db is None:
            raise HTTPException(409, "Task executor requires a database for durable runs")
        # Runs are read back through os.dbs by id, so they must be stored in an instance AgentOS serves.
        if not any(store is run_db for store in self.os.dbs.get(run_db.id, [])):
            raise HTTPException(409, "Task executor database must be a database AgentOS serves")
        # Every attempt of a Task is read from the database of its first one, whichever executor ran it.
        attempted = any(entry.get("attempt") for entry in value.get("transitions") or [])
        if (value.get("job_id") or attempted) and self.run_database(value) is not run_db:
            raise HTTPException(409, "A Task's runs must stay in the database of its first run")
        return run_db

    async def task_message(self, value: Dict[str, Any]) -> str:
        try:
            return await _task_input(self.manager, value, accepted_execution=True)
        except LookupError as exc:
            raise HTTPException(404, str(exc))
        except ValueError as exc:
            raise HTTPException(409, str(exc))
        except NotImplementedError:
            raise HTTPException(503, "Company wiki is not supported by the configured database")

    async def state(self, value: Dict[str, Any], app: Any) -> Dict[str, Any]:
        queue = getattr(getattr(app, "state", None), "queue_worker", None)
        ticket = await queue.store.get_job(value["job_id"]) if value.get("job_id") and queue is not None else None
        return _task_state(value, ticket)

    async def run_evidence(self, value: Dict[str, Any]) -> Dict[str, Any]:
        """What the latest attempt's run recorded, read from the run itself and summarized without outputs."""
        from agno.company.evidence import run_evidence

        if not value.get("job_id"):
            return {}
        try:
            row = await _call(self.run_database(value), "get_run", value["job_id"], deserialize=False)
        except (HTTPException, _TaskRunUnavailable) as exc:
            detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
            return {"evidence_note": f"The run could not be read: {detail}"}
        if row is None:
            return {"evidence_note": "The run is not recorded yet."}
        items, note = run_evidence(row.get("run_data") or {})
        return {"evidence": items, **({"evidence_note": note} if note else {})}

    async def runs(self, value: Dict[str, Any], limit: int, page: int) -> Tuple[List[Dict[str, Any]], int]:
        """One page of the Task's runs and their count, over every session its attempts ran in.

        A Task that changed executor has a session for each executor that ran it. Their runs are
        listed a session at a time, the earliest executor's first, each in the order its session keeps.
        """
        if not any(entry.get("attempt") for entry in value.get("transitions") or []):
            return [], 0
        run_db = self.run_database(value)
        rows: List[Dict[str, Any]] = []
        total, start = 0, (page - 1) * limit
        for session_id in task_sessions(value):
            wanted = limit - len(rows)
            if wanted <= 0:
                _, count = await _call(run_db, "get_runs", session_id=session_id, limit=1, page=1, deserialize=False)
                total += count
                continue
            # The part of this session that falls on the page, read in the store's own pages.
            offset = max(start - total, 0)
            at, skip, found = offset // limit + 1, offset % limit, []
            while True:
                part, count = await _call(
                    run_db, "get_runs", session_id=session_id, limit=limit, page=at, deserialize=False
                )
                found.extend(part[skip:])
                skip = 0
                if len(found) >= wanted or at * limit >= count:
                    break
                at += 1
            rows.extend(found[:wanted])
            total += count
        return rows, total

    async def _task_of_run(self, store: Any, row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """The Task a stored run belongs to, or None.

        A run in the Task's current session is found by that session. A run of a session the Task
        left is found through the attempt it belongs to. That attempt names its Task: in its
        metadata when it executed, and in its input, which also a run cancelled while queued and a
        run stored before attempts carried the metadata hold. The Task's own history decides: it
        must list the session, and the attempt's run id must be the one an attempt of that Task has.
        """
        tasks, _ = await _call(self.db, "get_tasks", session_id=row["session_id"], limit=1)
        if tasks:
            return tasks[0]
        top: Optional[Dict[str, Any]] = row
        for _ in range(10):
            if top is None or not top.get("parent_run_id"):
                break
            top = await _call(store, "get_run", top["parent_run_id"], deserialize=False)
        task_id = _named_task(top or {})
        if task_id is None:
            return None
        value = await _call(self.db, "get_task", task_id)
        if value is None or row["session_id"] not in task_sessions(value):
            return None
        attempts = [entry["attempt"] for entry in value.get("transitions") or [] if entry.get("attempt")]
        mine = (top or {}).get("run_id") in {task_run_id(task_id, attempt) for attempt in attempts}
        return value if mine else None

    async def run_task(self, run_id: str, app: Any) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """A Task run's queue ticket, or what its stored run says once the ticket is gone, and its Task."""
        if self.db is None:
            raise HTTPException(503, "Company requires a database")
        if type(self.db).get_tasks in (BaseDb.get_tasks, AsyncBaseDb.get_tasks):
            raise HTTPException(503, "Company tasks not supported by the configured database")
        queue = getattr(app.state, "queue_worker", None)
        job = await queue.store.get_job(run_id) if queue is not None else None
        task_id = (job.get("payload") or {}).get("company_task_id") if job else None
        if job is not None and task_id:
            return job, await self.task(task_id)
        # Ordinary run rows outlive their queue tickets. Resolve their owning Task from the run:
        # by its session, or by the attempt it belongs to, without introducing a run ledger.
        stores = {id(store): store for group in self.os.dbs.values() for store in group}
        for store in stores.values():
            row = await _call(store, "get_run", run_id, deserialize=False)
            if row is None:
                continue
            value = await self._task_of_run(store, row)
            if value is None:
                continue
            kind = row["run_type"]
            return {
                "id": run_id,
                "session_id": row["session_id"],
                "component_type": kind,
                "component_id": row.get(kind + "_id"),
                "status": row["status"].lower(),
            }, value
        raise HTTPException(404, "Company run not found")

    async def cancel(self, run_id: str, caller: _StartCaller) -> Response:
        """Cancel a Task's run through its executor's cancel route, for the HTTP API and the Super Agent alike.

        The caller must be allowed to run the executor. A run the queue no longer holds has its
        Task result saved here; a live ticket saves its own when the queue settles it. A run that
        has already ended is not sent to the cancel route: its Task result is saved, and it is refused.
        """
        job, value = await self.run_task(run_id, caller.app)
        target = {"executor_type": job["component_type"], "executor_id": job["component_id"]}
        self.executor(target)
        path = self.endpoint(target)
        await caller.require_accept(path)
        if (job.get("payload") or {}).get("company_task_id"):
            value = await _reserve_task(self.db, job) or value
        original_db = self.run_database(value)
        run = await _call(original_db, "get_run", run_id, deserialize=False)
        if run is not None and run["session_id"] not in task_sessions(value):
            raise _TaskRunConflict("Run identifier conflicts with another session")
        owner = _reservation_owner(value, run) if run is not None else job.get("user_id")
        # A ticket is live while queued, running or paused; a stored run whose ticket is gone, while pending,
        # running or paused.
        if job["status"] not in {"pending", "queued", "running", "paused"}:
            if run is not None:
                queue = getattr(caller.app.state, "queue_worker", None)
                await _reconcile_task_run(self.db, original_db, value, run, owner, worker=queue)
            raise _TaskRunEnded("Company run has already ended")
        response = await _run_route(
            caller,
            path + f"/{quote(run_id, safe='')}/cancel",
            "POST",
            owner=owner,
            session_id=job["session_id"],
        )
        if response.status_code < 300:
            run = await _call(original_db, "get_run", run_id, deserialize=False)
            if run is not None:
                owner = _reservation_owner(value, run)
                queue = getattr(caller.app.state, "queue_worker", None)
                await _cancel_ticketless_pending_run(original_db, value, run, owner, queue)
                ticket = await queue.store.get_job(run_id) if queue is not None else None
                # A live ticket saves its own Task result when the queue settles it.
                if ticket is None or ticket["status"] in {"completed", "failed", "cancelled"}:
                    await _reconcile_task_run(self.db, original_db, value, run, owner, worker=queue)
        return response

    async def submit(
        self,
        task_id: str,
        caller: _StartCaller,
        attempt: Optional[int],
        value: Dict[str, Any],
        message: Optional[str],
    ):
        from agno.company.execution import _automatic_task

        # The route checks this before accepting a Backlog Task; Super Agent's start reaches only this
        # path, and must be refused here rather than at the worker's claim.
        reason = await _project_run_block(self.db, value)
        if reason:
            raise HTTPException(409, reason)
        self.executor(value)
        if _automatic_task.get() is None:
            await caller.require_accept(self.endpoint(value))
        # A sandboxed executor is queued like any other. Each executor of a Task has its own session on
        # it, so its own sandbox, checkout and checkpoints; the queue's max_concurrency bounds how many
        # run at once.
        return await self.dispatch(task_id, caller, attempt, value, message)

    async def dispatch(
        self,
        task_id: str,
        caller: _StartCaller,
        attempt: Optional[int],
        value: Dict[str, Any],
        message: Optional[str],
    ):
        from agno.company.execution import _automatic_task

        observed = _automatic_task.get()
        if observed is not None and any(value[key] != observed[key] for key in ("id", "status", "updated_at")):
            raise HTTPException(409, "Task acceptance changed before automatic dispatch")
        component = self.executor(value)
        path = self.endpoint(value)
        if observed is not None:
            # Recheck the saved accepting authority at the Task route boundary.
            # Managed providers decide for that human, not the transport principal.
            authority = caller.authorization()
            if authority is None and caller.authorization_enabled:
                raise HTTPException(403, "Task acceptance has no saved caller authority")
            if authority is not None:
                try:
                    await authority.arequire(value["executor_type"] + "s", "run", value["executor_id"])
                except PermissionError as exc:
                    raise HTTPException(403, str(exc)) from exc
        queue = self.worker(caller.app)
        started_by = caller.resolve_user()
        if observed is not None:
            started_by = value.get("accepted_by")
        # An omitted attempt joins the reserved run, otherwise it starts the next attempt.
        if attempt is None:
            attempt = _pending_task_attempt(value) or task_next_attempt(value)
        # Review requests start the next attempt; an old attempt is not a revision.
        # Validate before looking up tickets so retained runs cannot bypass this gate.
        # Naming the attempt whose run failed or was cancelled joins that run, as it did while it ran.
        ended = task_run_id(task_id, attempt) == value.get("job_id") and (value.get("result") or {}).get("status") in {
            "ERROR",
            "CANCELLED",
        }
        if (
            value["status"] == "ready"
            or (value["status"] == "in_review" and not ended)
            or (value["status"] == "backlog" and attempt > 1)
        ):
            try:
                task_run_fields(value, attempt, started_by)
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
        run_id = task_run_id(task_id, attempt)
        existing = await queue.store.get_job(run_id)
        if existing is not None:
            if (existing.get("payload") or {}).get("company_task_id") != task_id:
                raise HTTPException(409, "Run identifier conflicts with another submission")
            reserved = await _reserve_task(self.db, existing)
            if (
                reserved is not None
                and existing["status"] in {"completed", "failed", "cancelled"}
                and _pending_task_attempt(reserved) is not None
            ):
                from agno.company.execution import _recover_task

                # A finished ticket's unsaved Task result is rebuilt from its run row.
                await _recover_task(self.os, queue, reserved)
            return JSONResponse(
                {
                    "run_id": run_id,
                    "session_id": existing["session_id"],
                    "status": ticket_status_to_api(existing["status"]),
                },
                status_code=202,
            )
        # Queue retention does not erase idempotency: the Task session's run row
        # remains the authority after the ticket has been cleaned up.
        if value.get("job_id"):
            original_db = self.run_database(value)
            prior_run = await _call(original_db, "get_run", run_id, deserialize=False)
            if prior_run is not None:
                if prior_run["session_id"] != value["session_id"]:
                    raise _TaskRunConflict("Run identifier conflicts with another session")
                await _reconcile_task_run(
                    self.db,
                    original_db,
                    value,
                    prior_run,
                    _reservation_owner(value, prior_run),
                    worker=queue,
                )
                return JSONResponse(
                    {"run_id": run_id, "session_id": value["session_id"], "status": prior_run["status"]},
                    status_code=202,
                )
        if value["status"] not in {"ready", "in_progress", "in_review"} or not value.get("executor_id"):
            raise HTTPException(409, "Only accepted work can be started")
        run_db = self.executor_database(value, component)
        if value.get("job_id") and value["job_id"] != run_id:
            previous = await queue.store.get_job(value["job_id"])
            previous_status = previous["status"] if previous else None
            if previous is None:
                previous_run = await _call(run_db, "get_run", value["job_id"], deserialize=False)
                if previous_run:
                    await _cancel_ticketless_pending_run(
                        run_db,
                        value,
                        previous_run,
                        _reservation_owner(value, previous_run),
                        queue,
                    )
                    previous_status = {"ERROR": "failed", "CANCELLED": "cancelled", "COMPLETED": "completed"}.get(
                        previous_run["status"]
                    )
                elif (value.get("result") or {}).get("run_id") == value["job_id"]:
                    previous_status = {"ERROR": "failed", "CANCELLED": "cancelled", "COMPLETED": "completed"}.get(
                        value["result"].get("status")
                    )
            if previous_status not in {"failed", "cancelled", "completed"}:
                raise HTTPException(409, "The previous Task run is still active")
            result = value.get("result") or {}
            projection_failed = result.get("run_id") == value["job_id"] and result.get("status") == "ERROR"
            if (
                previous_status == "completed"
                and not projection_failed
                and value["status"] not in {"in_review", "ready"}
            ):
                raise HTTPException(409, "Request revisions before starting another successful attempt")
        if _pending_task_attempt(value) is not None:
            from agno.company.execution import _recover_task

            recovered = await _recover_task(self.os, queue, value)
            if recovered is not None:
                return JSONResponse(
                    {"run_id": value["job_id"], "session_id": value["session_id"], "status": recovered["status"]},
                    status_code=202,
                )
            raise HTTPException(409, "Start the next Task attempt after accepting a retry")
        owner = _task_session_owner(value, component)
        await _prepare_task_session(run_db, value, owner)
        if message is None:
            message = await self.task_message(value)
        # Apply the ordinary run route's schema check before mutating the Task.
        # Rejected input must not consume an attempt or leave phantom active work.
        validate_seam_input(component, message)
        try:
            if _pending_task_attempt(value) != attempt:
                task_run_fields(value, attempt, started_by, run_db.id)
        except ValueError as exc:
            raise HTTPException(409, str(exc))
        from agno.agent import Agent
        from agno.company.context import context_sent
        from agno.company.execution import _another_executor_ran
        from agno.team import Team

        # Agents and teams take the history switch per run. A workflow and an external agent do not.
        without_history = isinstance(component, (Agent, Team)) and await _another_executor_ran(run_db, value)
        token = _task_submission.set(
            {
                "db": self.db,
                "task": value,
                "attempt": attempt,
                "run_db_id": run_db.id,
                "started_by": started_by,
                "automatic_dispatch": observed is not None,
                "requested_from": caller.requested_from,
                # What this input carries of the Task's context, recorded on the attempt it starts.
                "context_sent": context_sent(message),
                "without_history": without_history,
            }
        )
        try:
            return await _run_route(
                caller,
                path,
                "POST",
                owner=owner,
                form={
                    "message": message,
                    "stream": "false",
                    "background": "true",
                    "session_id": value["session_id"],
                    **({"user_id": owner} if owner is not None else {}),
                },
                key=f"company:{task_id}:{attempt}",
                run_metadata={COMPANY_TASK_METADATA_KEY: task_id},
            )
        finally:
            _task_submission.reset(token)


def get_company_runs_router(os: Any) -> APIRouter:
    router = APIRouter(
        prefix="/company",
        responses=MIGRATION_REQUIRED_RESPONSE,
        tags=["Company execution"],
        dependencies=[Depends(get_scoped_user_id), Depends(refuse_product_id)],
    )
    auth = get_authentication_dependency(os.settings)
    from agno.os.routers.company.attention import get_attention_router
    from agno.os.routers.company.findings import get_findings_router

    router.include_router(get_attention_router(os))
    router.include_router(get_findings_router(os))
    starter = _TaskStarter(os)
    db, manager = starter.db, starter.manager
    task, executor, endpoint = starter.task, starter.executor, starter.endpoint
    run_database, executor_database, task_message = (
        starter.run_database,
        starter.executor_database,
        starter.task_message,
    )

    def worker(request: Request):
        return starter.worker(request.app)

    async def withdraw(task_id: str, request: Request, accepted: Dict[str, Any], reason: str) -> None:
        from agno.utils.log import log_error

        try:
            current = await task(task_id)
            # Withdraw only the unchanged, unstarted acceptance. Backlog and
            # its transition reason expose the work for human attention.
            if current["status"] != "ready" or current.get("job_id") != accepted.get("job_id"):
                return
            # A ticket committed before the start failed still runs this acceptance.
            queue = getattr(request.app.state, "queue_worker", None)
            if queue is not None:
                run_id = task_run_id(task_id, task_next_attempt(current))
                # A failed lookup must not read as "no ticket" and withdraw a committed run.
                try:
                    job = await queue.store.get_job(run_id, strict=True)
                except TypeError:
                    job = await queue.store.get_job(run_id)
                if job is not None and job["status"] not in {"failed", "cancelled"}:
                    return
            await _call(db, "transition_task", task_id, "backlog", reason, expected_updated_at=current["updated_at"])
        except Exception as exc:
            log_error(f"Failed to withdraw Task {task_id} after a refused start: {exc}")

    @router.post("/tasks/{task_id}/runs", status_code=202)
    async def start(task_id: str, request: Request, body: TaskRunCreate = TaskRunCreate(), _: bool = Depends(auth)):
        try:
            return await start_task(task_id, request, body)
        except _TaskRunUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except _TaskRunConflict as exc:
            raise HTTPException(409, str(exc)) from exc

    async def start_task(task_id: str, request: Request, body: TaskRunCreate):
        from agno.company.routines import _manager_call

        value = await task(task_id)
        reason = await _project_run_block(db, value)
        if reason:
            raise HTTPException(409, reason)
        # A retry joins the start while the Task is Ready or its attempt is unfinished; repeating it
        # after the run has ended would start another attempt, so it is refused.
        accepted_for = (value["status"] == "ready" or _pending_task_attempt(value) is not None) and (
            value.get("executor_type"),
            value.get("executor_id"),
        ) == (body.executor_type, body.executor_id)
        message: Optional[str] = None
        accepted: Optional[Dict[str, Any]] = None
        if body.executor_type is not None and not accepted_for:
            # Starting a Backlog Task with an executor accepts it first, with the same check as moving it to Ready.
            if value["status"] != "backlog":
                raise HTTPException(409, "Only a Backlog Task takes an executor when its run starts")
            target = {"executor_type": body.executor_type, "executor_id": body.executor_id}
            # Check what the start needs before accepting; a later refusal returns the Task to Backlog.
            component = executor(target)
            await _require_endpoint_permission(request, endpoint(target), "POST", action="accept")
            queue = worker(request)
            executor_database(value, component)
            # A withdrawn queued ticket stays live until the worker refuses it.
            previous = None
            if value.get("job_id"):
                try:
                    # A failed lookup must not read as "no ticket" and accept over a live run.
                    try:
                        previous = await queue.store.get_job(value["job_id"], strict=True)
                    except TypeError:
                        previous = await queue.store.get_job(value["job_id"])
                except Exception:
                    raise HTTPException(503, "Could not verify the Task run; retry the request")
            if previous is not None and previous["status"] not in {"failed", "cancelled", "completed"}:
                raise HTTPException(409, "The previous Task run is still active")
            message = await task_message(value)
            validate_seam_input(component, message)
            if body.attempt is not None and body.attempt != task_next_attempt(value):
                raise HTTPException(409, "Start the next Task attempt, or retry the original attempt")
            try:
                accepted = await _manager_call(
                    manager,
                    "transition_task",
                    task_id=task_id,
                    target="ready",
                    reason="Accepted to start a run",
                    accepted_by=getattr(request.state, "user_id", None),
                    executor_type=body.executor_type,
                    executor_id=body.executor_id,
                    expected_updated_at=value["updated_at"],
                    acknowledge_finding_on_start=await _proposal_acknowledgement(request, value),
                )
            except PermissionError as exc:
                raise HTTPException(403, str(exc)) from exc
            except ValueError as exc:
                accepted, detail = None, str(exc)
            else:
                detail = "Task changed while transitioning"
            value = await task(task_id)
            # A concurrent identical direct start may have accepted the Task first; join its run.
            if accepted is None and (
                value["status"] == "backlog"
                or (value.get("executor_type"), value.get("executor_id")) != (body.executor_type, body.executor_id)
            ):
                raise HTTPException(409, detail)
        try:
            response = await starter.submit(task_id, _StartCaller.from_request(request), body.attempt, value, message)
        except Exception as exc:
            if accepted is not None:
                reason = str(exc.detail) if isinstance(exc, HTTPException) else str(exc)
                await withdraw(task_id, request, accepted, reason)
            raise
        if accepted is not None and response.status_code >= 300:
            refusal = json.loads(bytes(response.body)).get("detail") if response.body else None
            await withdraw(task_id, request, accepted, str(refusal or "The run did not start"))
        return response

    @router.get("/tasks/{task_id}/runs", response_model=PaginatedResponse[Dict[str, Any]])
    async def runs(
        task_id: str,
        request: Request,
        limit: int = Query(20, ge=1, le=1000),
        page: int = Query(1, ge=1),
        _: bool = Depends(auth),
    ):
        get_scoped_user_id(request)
        value = await task(task_id)
        rows, total = await starter.runs(value, limit, page)
        return PaginatedResponse(
            data=rows,
            meta=PaginationInfo(page=page, limit=limit, total_count=total, total_pages=(total + limit - 1) // limit),
        )

    async def company_run(run_id: str, request: Request):
        return await starter.run_task(run_id, request.app)

    @router.get("/runs/{run_id}")
    async def get_run(run_id: str, request: Request, _: bool = Depends(auth)):
        get_scoped_user_id(request)
        job, value = await company_run(run_id, request)
        result = await _call(run_database(value), "get_run", run_id, deserialize=False)
        return result or {
            "run_id": run_id,
            "session_id": job["session_id"],
            "status": ticket_status_to_api(job["status"]),
            "content": job.get("error"),
        }

    @router.post("/runs/{run_id}/cancel")
    async def cancel(run_id: str, request: Request, _: bool = Depends(auth)):
        try:
            return await cancel_task_run(run_id, request)
        except _TaskRunUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except (_TaskRunConflict, _TaskRunEnded) as exc:
            raise HTTPException(409, str(exc)) from exc

    async def cancel_task_run(run_id: str, request: Request):
        get_scoped_user_id(request)
        return await starter.cancel(run_id, _StartCaller.from_request(request))

    @router.get("/attention")
    async def attention(request: Request, goal_id: Optional[str] = None, _: bool = Depends(auth)):
        get_scoped_user_id(request)
        if manager is None:
            raise HTTPException(503, "Company requires a database")
        try:
            return await _call(manager, "attention", goal_id)
        except NotImplementedError:
            raise HTTPException(503, "Company tasks are not supported by the configured database")

    return router
