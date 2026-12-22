"""Company Task execution using the platform's ordinary run and queue contracts."""

import asyncio
import json
from contextvars import ContextVar
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple
from uuid import uuid4

from agno.db.base import AsyncBaseDb
from agno.db.schemas.tasks import NEEDS_INPUT_KEY, task_run_id, task_worker
from agno.exceptions import ComponentRehydrationError, InputCheckError
from agno.registry._reserved import MINI_AGENT_ID, RESERVED_MANAGER_IDS
from agno.run.authorization import RunAuthorization

# Trusted, request-local handoff to the existing run routes. It never comes from
# a request field, tool argument, session state or run metadata.
_task_submission: ContextVar[Optional[Dict[str, Any]]] = ContextVar("company_task_submission", default=None)

_automatic_task: ContextVar[Optional[Dict[str, Any]]] = ContextVar("company_automatic_task", default=None)

# An already-authorized Company request may scope its executor session to a
# different owner. Bind the exception to exactly one internal route invocation.
_task_transport: ContextVar[Optional[Tuple[str, str, Optional[str]]]] = ContextVar(
    "company_task_transport", default=None
)


# How many times the queue may execute one attempt of a Task whose worker was lost. With one, a run that
# was executing when its server stopped or crashed is failed and never run again. With two, the queue
# runs it once more after a crash or a shutdown. That execution starts from the Task's input in the
# Task's session, so a tool call the lost execution made is made again. A run that failed by itself (an
# error, a timeout), completed, was cancelled or paused is not executed again for this: the queue's own
# setting still decides how often a failed run is retried. QueueConfig(max_attempts=...) above this
# applies as it is, to both.
TASK_RUN_MAX_ATTEMPTS = 2


class _TaskRunConflict(ValueError):
    """The persisted reservation conflicts with the observed execution state."""


class _TaskRunUnavailable(ValueError):
    """The original execution store or component is unavailable for recovery."""


class _TaskRunEnded(ValueError):
    """The run has already ended, so there is nothing to cancel."""


class _TaskRunRefused(InputCheckError):
    """A claimed Company run (a Task or a routine) may no longer start; the queue fails it without retrying."""


def _registered_component(registry: Any, executor_type: str, executor_id: Optional[str]) -> Any:
    """A code-defined component, else the published Studio version in the OS's component catalog."""
    if registry is None:
        return None
    component = getattr(registry, "get_" + executor_type)(executor_id)
    # Only the catalog AgentOS declared, never a guessed db, like the ordinary run routes.
    if component is not None or not executor_id or registry.component_db is None:
        return component
    from agno.agent.agent import get_agent_by_id
    from agno.team.team import get_team_by_id
    from agno.workflow.workflow import get_workflow_by_id

    load = {"agent": get_agent_by_id, "team": get_team_by_id, "workflow": get_workflow_by_id}[executor_type]
    try:
        return load(registry.component_db, executor_id, registry=registry, strict=True)
    except ComponentRehydrationError as exc:
        raise ValueError(str(exc)) from exc


def _served_routine_endpoints(agent_os: Any) -> Dict[str, List[str]]:
    """Refresh the worker's routes each poll, including published Studio components."""
    from agno.db.schemas.scheduler import build_run_endpoint

    endpoints = ["/company/attention"]
    registry = agent_os.registry
    kinds = ("agent", "team", "workflow")

    def add(kind: str, executor_id: str) -> None:
        endpoint = build_run_endpoint(kind, executor_id)
        endpoints.extend((endpoint, endpoint + "/"))

    for kind in kinds:
        for component in getattr(agent_os, kind + "s") or []:
            executor_id = getattr(component, "id", None)
            if not executor_id:
                continue
            registered = getattr(registry, "get_" + kind)(executor_id)
            if registered is None or component is registered:
                add(kind, executor_id)

    catalog = registry.component_db
    if catalog is not None:
        offset = 0
        while True:
            try:
                rows, total = catalog.list_components(limit=500, offset=offset)
            except Exception as exc:
                # Leave unknown Studio work for another poll without stopping ordinary schedules.
                from agno.utils.log import log_warning

                log_warning(f"Could not list published Routine executors: {exc}")
                break
            for row in rows:
                kind, executor_id = row["component_type"], row["component_id"]
                if (
                    kind in kinds
                    and row.get("current_version") is not None
                    and getattr(registry, "get_" + kind)(executor_id) is None
                ):
                    add(kind, executor_id)
            offset += len(rows)
            if not rows or offset >= total:
                break
    return {"company": endpoints}


def _unserved_executor_reason(agent_os: Any, kind: Optional[str], executor_id: Optional[str]) -> Optional[str]:
    """Only implicit Goals leave code-defined registry entries off the run routes.

    Check the owning OS, since several deployments can share a registry. Published
    Studio components are loaded by the run routes separately from code entries.
    """
    if not getattr(agent_os, "_implicit_goals", False) or not executor_id or kind not in ("agent", "team", "workflow"):
        return None
    component = getattr(agent_os.registry, "get_" + kind)(executor_id)
    if component is None:
        if any(getattr(served, "id", None) == executor_id for served in getattr(agent_os, kind + "s") or []):
            return None
        from agno.db.base import ComponentType

        catalog = agent_os.registry.component_db
        row = catalog.get_component(executor_id, component_type=ComponentType(kind)) if catalog is not None else None
        if row and row.get("current_version") is not None:
            return None
        return f"The {kind} '{executor_id}' is not served by this AgentOS."
    if any(component is served for served in getattr(agent_os, kind + "s") or []):
        return None
    return (
        f"The {kind} '{executor_id}' is registered but not served by this AgentOS. "
        f"Include it in AgentOS({kind}s=[...]) or select a served executor."
    )


def _executor(
    registry: Any,
    executor_type: Optional[str],
    executor_id: Optional[str],
    accepting: bool = False,
    *,
    agent_os: Any = None,
) -> Any:
    if (executor_type, executor_id) == ("agent", MINI_AGENT_ID):
        # Among framework IDs only Mini Agent executes Tasks. It is served for Company runs, outside the registry lists.
        component = getattr(registry, "_mini_agent", None)
        if component is None:
            raise ValueError("Mini Agent is unavailable: configure GoalsConfig(model=...) or name another executor")
        return component
    if executor_type not in {"agent", "team", "workflow"} or executor_id in RESERVED_MANAGER_IDS:
        raise ValueError("Select a registered agent, team or workflow executor")
    component = _registered_component(registry, executor_type, executor_id)
    if component is None:
        raise ValueError("Task executor is missing from the registry")
    reason = _unserved_executor_reason(agent_os, executor_type, executor_id)
    if reason:
        raise ValueError(reason)
    if not accepting:
        from agno.agent import RemoteAgent
        from agno.team import RemoteTeam
        from agno.workflow import RemoteWorkflow

        if isinstance(component, (RemoteAgent, RemoteTeam, RemoteWorkflow)):
            raise ValueError("Task execution requires a local executor supported by the durable queue")
    _validate_executor_tools(component)
    return component


async def _call(target: Any, method: str, *args: Any, **kwargs: Any) -> Any:
    from agno.company.manager import AsyncCompanyManager

    fn = getattr(target, method)
    if isinstance(target, (AsyncBaseDb, AsyncCompanyManager)):
        return await fn(*args, **kwargs)
    return await asyncio.to_thread(fn, *args, **kwargs)


async def _project_run_block(db: Any, task: Dict[str, Any]) -> Optional[str]:
    project_id = task.get("project_id")
    if project_id is None:
        return None
    project = await _call(db, "get_project", project_id)
    if project is None:
        return None
    return {
        "proposed": "Approve the Project before starting Task work",
        "cancelled": "Cannot start Task work in a cancelled Project",
    }.get(project["status"])


def _queued_run_id() -> str:
    submission = _task_submission.get()
    return task_run_id(submission["task"]["id"], submission["attempt"]) if submission else str(uuid4())


async def _reserve_task(db: Any, job: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Apply a committed ticket to its unchanged acceptance, once across submitter and worker."""
    payload = job["payload"]
    task = await _call(db, "get_task", payload["company_task_id"])
    if task is None:
        return None
    history = payload["company_task_transitions"]
    if task["transitions"] == history:
        # Queue JSON may reorder keys. Preserve the Task store's representation
        # for its conditional update after comparing the decoded history.
        reserved = await _call(
            db,
            "start_task_run",
            task["id"],
            payload["company_task_attempt"],
            task["transitions"],
            user_id=payload.get("company_started_by", job.get("user_id")),
            run_db_id=payload["company_run_db_id"],
            session_user_id=job.get("user_id"),
            automatic_dispatch=payload.get("company_automatic_dispatch"),
            **({"requested_from": payload["company_requested_from"]} if payload.get("company_requested_from") else {}),
            **({"context_sent": payload["company_context_sent"]} if payload.get("company_context_sent") else {}),
        )
        task = reserved or await _call(db, "get_task", task["id"])
    if (
        task is None
        or task["job_id"] != job["id"]
        or task["transitions"][:-1] != history
        or task["transitions"][-1].get("attempt") != payload["company_task_attempt"]
    ):
        return None
    return task


def _pending_task_attempt(task: Dict[str, Any]) -> Optional[int]:
    """Identify an unfinished reservation without authorizing another attempt."""
    history = task.get("transitions") or []
    attempt = history[-1].get("attempt") if history else None
    if (
        task["status"] == "in_progress"
        and task.get("result") is None
        and isinstance(attempt, int)
        and not isinstance(attempt, bool)
        and attempt > 0
        and history[-1].get("target") == "in_progress"
        and task.get("job_id") == task_run_id(task["id"], attempt)
    ):
        return attempt
    return None


def _task_run_database(os: Any, task: Dict[str, Any]) -> Any:
    """Resolve the original run store even if the executor's database has changed."""
    store_ids = [entry.get("run_db_id") for entry in task["transitions"] if entry.get("attempt")]
    if store_ids and store_ids[0]:
        stores = list({id(store): store for store in os.dbs.get(store_ids[0], [])}.values())
        if len(stores) == 1:
            return stores[0]
        raise _TaskRunUnavailable("Task session database is unavailable or ambiguous")
    return getattr(_executor(os.registry, task["executor_type"], task["executor_id"]), "db", None)


def _check_run_database(
    task: Dict[str, Any], executor_type: Optional[str], executor_id: Optional[str], component: Any
) -> None:
    """Check that a change of executor keeps the Task's runs in the database of its first run."""
    if task_worker(task) in (None, (executor_type, executor_id)):
        return
    store_ids = [entry.get("run_db_id") for entry in task.get("transitions") or [] if entry.get("attempt")]
    # The stored history names the database by id only.
    run_db = getattr(component, "db", None)
    if store_ids and store_ids[0] and (run_db is None or run_db.id != store_ids[0]):
        raise ValueError("A Task's runs must stay in the database of its first run")


def _reservation_owner(task: Dict[str, Any], run: Dict[str, Any]) -> Optional[str]:
    """Use the recorded starter only for reservations predating stable ownership."""
    for entry in task.get("transitions") or []:
        attempt = entry.get("attempt")
        if attempt and task_run_id(task["id"], attempt) == run["run_id"]:
            owner = entry.get("session_user_id", task.get("user_id") if "started_by" in entry else entry.get("user_id"))
            if run.get("user_id") != owner:
                raise _TaskRunConflict("Task run owner does not match its reservation")
            return owner
    raise _TaskRunConflict("Task run has no recorded reservation")


def _task_session_owner(task: Dict[str, Any], component: Any) -> Optional[str]:
    """Retain the accountable owner, or the recorded executor default for unowned work."""
    if task.get("user_id") is not None:
        return task["user_id"]
    for entry in task.get("transitions") or []:
        if entry.get("attempt") and entry.get("session_user_id") is not None:
            return entry["session_user_id"]
    return getattr(component, "user_id", None)


async def _prepare_task_session(run_db: Any, task: Dict[str, Any], owner: Optional[str]) -> None:
    """Adopt an idle legacy session only with its original reservation's ownership proof."""
    from agno.db.base import SessionType
    from agno.os.middleware.user_scope import assert_session_writable

    kind = SessionType(task["executor_type"])
    session = await _call(run_db, "get_session", task["session_id"], session_type=kind, deserialize=False)
    if session and session.get("user_id") not in {None, owner}:
        entries = [entry for entry in task["transitions"] if entry.get("attempt")]
        first = entries[0] if entries else {}
        legacy_owner = first.get("session_user_id", first.get("user_id") if "started_by" not in first else owner)
        if first and legacy_owner == session["user_id"]:
            run = await _call(run_db, "get_run", task_run_id(task["id"], first["attempt"]), deserialize=False)
            if run and run["session_id"] == task["session_id"] and _reservation_owner(task, run) == session["user_id"]:
                await _call(
                    run_db,
                    "reassign_session_owner",
                    task["session_id"],
                    previous_user_id=session["user_id"],
                    user_id=owner,
                )
    await assert_session_writable(run_db, task["session_id"], owner, session_type=kind)


async def _recover_task(os: Any, worker: Any, task: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Reconcile reserved work independently of current dispatch authority; never enqueue."""
    if not task.get("job_id"):
        return None
    run_db = _task_run_database(os, task)
    if run_db is None:
        raise _TaskRunUnavailable("Task run database is unavailable")
    run = await _call(run_db, "get_run", task["job_id"], deserialize=False)
    ticket = await worker.store.get_job(task["job_id"])
    pending = _pending_task_attempt(task) is not None
    if run is not None:
        if run["session_id"] != task["session_id"]:
            raise _TaskRunConflict("Run identifier conflicts with another session")
        owner = _reservation_owner(task, run)
        if not pending:
            await _cancel_ticketless_pending_run(run_db, task, run, owner, worker)
        repaired = await _reconcile_task_run(os._company_db, run_db, task, run, owner, worker=worker)
        if pending:
            if ticket is not None and run["status"] not in {"COMPLETED", "ERROR", "CANCELLED"}:
                return {"status": "already_submitted", "run_id": task["job_id"]}
            return {
                "status": run["status"],
                "run_id": run["run_id"],
                "action": "reconciled" if repaired else "observed",
            }
    elif pending:
        if ticket is not None:
            return {"status": "already_submitted", "run_id": task["job_id"]}
        result = {
            "run_id": task["job_id"],
            "status": "CANCELLED",
            "content": "Reserved attempt lost its queue ticket and run; start the next attempt to retry.",
        }
        updated = await _call(
            os._company_db,
            "complete_task_run",
            task["id"],
            task["job_id"],
            result,
            expected_transitions=task["transitions"],
        )
        return {"status": "CANCELLED", "run_id": task["job_id"], "action": "reconciled" if updated else "observed"}
    return None


async def _cancel_ticketless_pending_run(
    run_db: Any,
    task: Dict[str, Any],
    run: Dict[str, Any],
    caller: Optional[str],
    worker: Any,
    is_admin: bool = False,
) -> None:
    """Close an orphaned Pending attempt; observe Running until durable completion."""
    if (
        worker is None
        or run["status"] not in {"PENDING", "RUNNING"}
        or run["run_id"] != task.get("job_id")
        or run["session_id"] != task.get("session_id")
    ):
        return
    from agno.db.base import SessionType
    from agno.os.middleware.user_scope import assert_session_writable

    await assert_session_writable(
        run_db, run["session_id"], caller, session_type=SessionType(run["run_type"]), is_admin=is_admin
    )
    if await worker.store.get_job(run["run_id"]) is not None:
        return
    current = await _call(run_db, "get_run", run["run_id"], deserialize=False)
    if current is None or current["session_id"] != task["session_id"]:
        raise _TaskRunConflict("Task run changed during recovery")
    if current["status"] != run["status"]:
        run.update(current)
        return
    if current["status"] in {"PENDING", "RUNNING"}:
        if current["status"] == "RUNNING":
            # Cancellation registries are not authoritative liveness records:
            # another process may own the run, or its registration may expire.
            # Wait for durable completion or an explicit cancellation request.
            run.update(current)
            return
        # A lost Pending ticket must not replay possibly executed side effects.
        kind = current["run_type"]
        job = {
            "id": run["run_id"],
            "session_id": task["session_id"],
            "component_type": kind,
            "component_id": current.get(kind + "_id"),
            "user_id": current.get("user_id"),
            "attempt": (current.get("run_data") or {}).get("queue_attempt"),
        }
        component = await worker._aresolve_job_component(job)
        if component is None or getattr(component, "db", None) is not run_db:
            raise _TaskRunUnavailable("Original Task executor database is unavailable for recovery")
        reason = "Queue ticket lost before completion; this attempt was cancelled. Start the next attempt to retry."
        cancelled = await _call(
            run_db,
            "cancel_pending_run",
            run["run_id"],
            session_id=task["session_id"],
            reason=reason,
            user_id=current.get("user_id"),
            expected_status=current["status"],
        )
        if cancelled:
            await component.acancel_run(run["run_id"])
        # The worker may have advanced to Running or settled the run while we
        # were resolving its executor. Reconcile that winner without rewriting it.
        current = await _call(run_db, "get_run", run["run_id"], deserialize=False)
        if current is None or current["status"] == "PENDING":
            raise RuntimeError("Ticketless Task cancellation has not reached durable storage")
    run.update(current)


async def _reconcile_task_run(
    db: Any,
    run_db: Any,
    task: Dict[str, Any],
    run: Dict[str, Any],
    caller: Optional[str],
    is_admin: bool = False,
    worker: Any = None,
) -> bool:
    """Repair a missing result without enqueueing or overwriting a newer acceptance."""
    if (
        _pending_task_attempt(task) is None
        or run["run_id"] != task["job_id"]
        or run["session_id"] != task["session_id"]
        or run["status"] not in {"COMPLETED", "ERROR", "CANCELLED", "PENDING", "RUNNING"}
    ):
        return False
    from agno.db.base import SessionType
    from agno.os.middleware.user_scope import assert_session_writable

    await assert_session_writable(
        run_db, task["session_id"], caller, session_type=SessionType(task["executor_type"]), is_admin=is_admin
    )
    await _cancel_ticketless_pending_run(run_db, task, run, caller, worker, is_admin=is_admin)
    if run["status"] not in {"COMPLETED", "ERROR", "CANCELLED"}:
        return False
    data = run.get("run_data") or {}
    result = {
        "run_id": run["run_id"],
        "status": run["status"],
        "content": data.get("content"),
        "content_type": data.get("content_type"),
    }
    invoked = _invoked_components(data)
    if invoked:
        result["invoked"] = invoked
    question = _needs_input(task, data, invoked) if run["status"] == "COMPLETED" else None
    if question:
        result[NEEDS_INPUT_KEY] = question
    updated = await _call(
        db,
        "complete_task_run",
        task["id"],
        run["run_id"],
        result,
        expected_transitions=task["transitions"],
    )
    return updated is not None


async def _another_executor_ran(run_db: Any, task: Dict[str, Any]) -> bool:
    """Whether the Task's current session holds an attempt by a component other than its current executor.

    An agent or team reads the earlier runs of its session as its own conversation. A new executor
    gets a session of its own on the Task. A session still holds another component's runs when the
    Task changed executor while its attempts did not yet record who ran them.
    """
    kind, key = task["executor_type"], task["executor_type"] + "_id"
    page = 1
    while True:
        rows, total = await _call(
            run_db, "get_runs", session_id=task["session_id"], limit=100, page=page, deserialize=False
        )
        for row in rows:
            # A run with a parent belongs to the attempt that started it.
            if row.get("parent_run_id") is None and (
                row.get("run_type") != kind or row.get(key) != task["executor_id"]
            ):
                return True
        if page * 100 >= total:
            return False
        page += 1


async def _enqueue_ticket(worker: Any, job: Dict[str, Any]) -> Dict[str, Any]:
    submission = _task_submission.get()
    if submission is None:
        return await worker.store.enqueue_job(job, max_depth=worker.config.max_queue_depth)
    task = submission["task"]
    history = task["transitions"]
    if _pending_task_attempt(task) is not None:
        raise ValueError("An existing Task reservation cannot enqueue new work")
    kwargs = dict(job["payload"].get("kwargs") or {})
    if submission.get("without_history"):
        # The new executor starts from the brief. With no earlier messages it also has no stored
        # provider response of the other component to continue from.
        kwargs["add_history_to_context"] = False
    allowed = job.get("max_attempts") or 1
    job = {
        **job,
        "max_attempts": max(allowed, TASK_RUN_MAX_ATTEMPTS),
        "payload": {
            **job["payload"],
            # The executions beyond the queue's own setting are only for a run whose worker was lost.
            **({"max_failed_attempts": allowed} if allowed < TASK_RUN_MAX_ATTEMPTS else {}),
            **({"kwargs": kwargs} if kwargs else {}),
            "company_task_id": task["id"],
            "company_task_transitions": history,
            "company_task_attempt": submission["attempt"],
            "company_run_db_id": submission["run_db_id"],
            "company_started_by": submission.get("started_by"),
            "company_automatic_dispatch": submission["automatic_dispatch"],
            **({"company_requested_from": submission["requested_from"]} if submission.get("requested_from") else {}),
            **({"company_context_sent": submission["context_sent"]} if submission.get("context_sent") else {}),
        },
    }
    try:
        result = await worker.store.enqueue_job(job, max_depth=worker.config.max_queue_depth)
    except Exception:
        # Queue keys are user-scoped. Simultaneous collaborators still share the
        # deterministic Task run id; an INSERT collision returns its committed winner.
        existing = await worker.store.get_job(job["id"])
        if existing is None or (existing.get("payload") or {}).get("company_task_id") != task["id"]:
            raise
        result = {"accepted": False, "reason": "duplicate", "job": existing}
    if result["job"] is not None:
        # Acceptance is the committed queue ticket. A rejected enqueue leaves the
        # Task untouched; a crash here is recovered by the worker before execution.
        reserved = await _reserve_task(submission["db"], result["job"])
        if reserved is None and result["accepted"]:
            current = await _call(submission["db"], "get_task", task["id"])
            # A fast worker may already have reserved and completed this attempt.
            # Its committed start still counts as acceptance, even after review.
            if current is None or current.get("job_id") != result["job"]["id"]:
                from fastapi import HTTPException

                # Abort a fresh ticket whose acceptance was revoked during submission.
                # If already claimed, the worker's acceptance check rejects execution.
                await worker.acancel_queued(result["job"]["id"])
                raise HTTPException(409, "Task acceptance was changed or revoked")
    return result


async def _check_task(worker: Any, job: Dict[str, Any]) -> None:
    task_id = (job.get("payload") or {}).get("company_task_id")
    if not task_id:
        return
    db = getattr(worker, "_company_db", None)
    if db is None:
        raise ValueError("Company is unavailable for this queued Task")
    current = await _call(db, "get_task", task_id)
    if current is not None and not (job.get("payload") or {}).get("continue"):
        reason = await _project_run_block(db, current)
        if reason:
            raise _TaskRunRefused(reason)
    task = await _reserve_task(db, job)
    if (
        task is None
        or task["job_id"] != job["id"]
        or task["status"] != "in_progress"
        or task["executor_id"] != job["component_id"]
        or task["executor_type"] != job["component_type"]
    ):
        raise _TaskRunRefused("Task acceptance was changed or revoked")
    from agno.company.routines import _check_automatic_policy

    try:
        await _check_automatic_policy(getattr(worker, "_company_schedule_db", None), task)
    except ValueError as exc:
        raise _TaskRunRefused(str(exc)) from exc
    from agno.run.authorization import AUTHORIZATION_KEY, current_authorization

    authority = current_authorization()
    if isinstance(authority, _ExecutorAuthorization):
        acceptances = [entry for entry in task["transitions"] if entry.get("target") == "ready"]
        # A person read the brief of a Task they accepted. Nobody read one a policy accepted.
        authority.run_components = [] if acceptances and acceptances[-1].get("auto_accept") else None
        authority.goal_id = task["goal_id"]
    if authority is not None:
        try:
            await authority.arequire(
                {"agent": "agents", "team": "teams", "workflow": "workflows"}[job["component_type"]],
                "run",
                job["component_id"],
            )
        except PermissionError as exc:
            raise _TaskRunRefused(str(exc)) from exc
    if isinstance(authority, _ExecutorAuthorization):
        from agno.os.authz.run_context import restore_authorization

        # Starting work must not expand the components its acceptance authorized.
        # Keep the starter's checks too, including throughout nested delegation.
        acceptance = acceptances[-1] if acceptances else {}
        snapshot = acceptance.get(AUTHORIZATION_KEY)
        if snapshot is not None:
            authority.acceptance = restore_authorization(worker.authorization_app, snapshot, saved=True)
        elif AUTHORIZATION_KEY not in acceptance or authority.original is not None:
            # Legacy or unscoped acceptance is not a grant to an authenticated starter.
            authority.run_components = []
    component = await worker._aresolve_job_component(job)
    try:
        _validate_executor_tools(component)
    except ValueError as exc:
        raise _TaskRunRefused(str(exc)) from exc


async def _apply_decided_approvals(db: Any, paused: Any) -> Optional[int]:
    """Apply each decided approval to the requirement of a paused run that waits on it, and count them.

    None when a requirement still waits: on an approval not yet decided, or on a person's own answer.
    """
    from agno.run.approval import apply_approval_record

    applied = 0
    # The stored run is read, not the approval record: the record leaves out the audit tools of its pause.
    for requirement in getattr(paused, "requirements", None) or []:
        if requirement.is_resolved():
            continue
        tool = requirement.tool_execution
        approval_id = getattr(tool, "approval_id", None)
        if getattr(tool, "approval_type", None) != "required" or approval_id is None:
            return None
        record = await _call(db, "get_approval", approval_id)
        if record is None or record.get("status") == "pending":
            return None
        # An approval can be given without the input or the result its tool waits on.
        apply_approval_record(paused, tool, record)
        if not requirement.is_resolved():
            return None
        applied += 1
    return applied


async def _decided_step_requirements(db: Any, run: Any) -> Optional[List[Dict[str, Any]]]:
    """A paused workflow run's step requirements with each decided approval applied, as its continue takes them.

    None when the run is left as it is: a step waits on a person, or no approval was decided.
    """
    from agno.run.requirement import RunRequirement

    if getattr(run, "active_error_requirements", None):
        return None
    decided: List[Dict[str, Any]] = []
    applied = 0
    for step in getattr(run, "step_requirements", None) or []:
        if step.needs_confirmation or step.needs_output_review or step.needs_user_input or step.needs_route_selection:
            return None
        sent = step.to_dict()
        if step.requires_executor_input:
            # A step holds what its agent or team waits on as plain data: the stored run is left as it is.
            waits = sent.get("executor_requirements") or []
            if not all(isinstance(entry, dict) for entry in waits):
                return None
            paused = SimpleNamespace(requirements=[RunRequirement.from_dict(entry) for entry in waits])
            count = await _apply_decided_approvals(db, paused)
            if count is None:
                return None
            sent["executor_requirements"] = [requirement.to_dict() for requirement in paused.requirements]
            applied += count
        decided.append(sent)
    return decided if applied else None


async def continue_decided_task_run(worker: Any, run_id: Optional[str], task_id: Optional[str] = None) -> bool:
    """Put a Task's paused run back on its ticket once every approval it waits on is decided.

    A Task run is unattended: nobody is in a chat to continue it after the decision. This is called when
    an approval is resolved and again when the ticket parks, so a decision that came first is not lost.
    The run continues as it was started and applies each decision itself, approved or rejected. A
    workflow applies none, so its ticket carries its step requirements with each decision applied. False
    when the run is left as it is: not a Task's run, an approval still pending, or a tool or a step that
    waits on a person's own answer.

    task_id is the Task an approval names. Its current run is the one continued: an approval a team's
    member or a workflow's step raised carries that run, and the ticket is the team's or the workflow's.
    """
    if worker is None or not (run_id or task_id):
        return False
    from agno.os.job_queue import acontinue_via_queue, payload_is_queueable
    from agno.run.base import RunStatus
    from agno.utils.log import log_warning

    try:
        if task_id and getattr(worker, "_company_db", None) is not None:
            task = await _call(worker._company_db, "get_task", task_id)
            run_id = (task or {}).get("job_id") or run_id
        job = await worker.store.get_job(run_id) if run_id else None
        if job is None or not (job.get("payload") or {}).get("company_task_id"):
            return False
        run_id = job["id"]
        component, run = await worker._aread_job_run(job)
        status = getattr(run, "status", None)
        if run is None or str(getattr(status, "value", status)).upper() != RunStatus.paused.value:
            return False
        payload: Dict[str, Any] = {"continue_from": "end", "kwargs": {}}
        if job["component_type"] == "workflow":
            steps = await _decided_step_requirements(component.db, run)
            if steps is None or not payload_is_queueable(steps):
                return False
            payload = {"step_requirements": steps}
        elif not await _apply_decided_approvals(component.db, run):
            return False
        accepted = await acontinue_via_queue(
            worker,
            run_id,
            payload,
            component_type=job["component_type"],
            component_id=job["component_id"],
            as_submitted=True,
        )
    except Exception as exc:
        log_warning(f"Could not continue Task run {run_id} after its approvals were decided: {exc}")
        return False
    return (accepted or {}).get("outcome") in ("queued", "attach")


async def _project_run(worker: Any, job: Dict[str, Any], status: str, error: Optional[str] = None) -> None:
    task_id = (job.get("payload") or {}).get("company_task_id")
    if not task_id or status not in {"completed", "failed", "cancelled"}:
        return
    db = getattr(worker, "_company_db", None)
    if db is None:
        raise ValueError("Company is unavailable for this queued Task")
    task = await _reserve_task(db, job)
    if task is None:
        return
    result: Dict[str, Any] = {
        "run_id": job["id"],
        "status": "CANCELLED" if status == "cancelled" else "ERROR",
        "content": error or ("Run cancelled" if status == "cancelled" else None),
    }
    if status != "completed":
        # A run that failed or was cancelled may already have started components.
        invoked = _invoked_components(await _unfinished_run(worker, job))
        if invoked:
            result["invoked"] = invoked
    if status == "completed":
        component = await worker._aresolve_job_component(job)
        if component is None:
            raise ValueError("Task executor is unavailable while saving results")
        output = await component.aget_run_output(job["id"], job["session_id"], user_id=job.get("user_id"))
        if output is None or str(getattr(output.status, "value", output.status)) != "COMPLETED":
            raise ValueError("Completed Task run is not durably readable")
        data = output.to_dict()
        result = {key: data.get(key) for key in ("run_id", "status", "content", "content_type")}
        invoked = _invoked_components(data)
        if invoked:
            result["invoked"] = invoked
        question = _needs_input(task, data, invoked)
        if question:
            result[NEEDS_INPUT_KEY] = question
    await _call(
        db,
        "complete_task_run",
        task_id,
        job["id"],
        result,
        expected_transitions=task["transitions"],
    )


async def _unfinished_run(worker: Any, job: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The saved run of a failed or cancelled attempt, or None when it saved none or cannot be read."""
    try:
        component = await worker._aresolve_job_component(job)
        if component is None:
            return None
        output = await component.aget_run_output(job["id"], job["session_id"], user_id=job.get("user_id"))
        return None if output is None else output.to_dict()
    except Exception as exc:
        from agno.utils.log import log_error

        log_error(f"Failed to read run {job['id']} for the components it started; saving its result: {exc}")
        return None


async def _project_run_before_settle(
    worker: Any, job: Dict[str, Any], status: str, error: Optional[str] = None
) -> None:
    """Save the Task result before its ticket finishes, unless the run row can rebuild it."""
    try:
        await _project_run(worker, job, status, error)
    except Exception as exc:
        if not await _run_row_settled(worker, job) or not await _reservation_recorded(worker, job):
            raise
        from agno.utils.log import log_error

        log_error(
            f"Failed to save the Task result for run {job['id']}; finishing its queue ticket so Company "
            f"recovery rebuilds the Task from the run row: {exc}"
        )


async def _run_row_settled(worker: Any, job: Dict[str, Any]) -> bool:
    try:
        component = await worker._aresolve_job_component(job)
        if component is None:
            return False
        output = await component.aget_run_output(job["id"], job["session_id"], user_id=job.get("user_id"))
    except Exception:
        return False
    status = getattr(output, "status", None)
    return str(getattr(status, "value", status)).upper() in {"COMPLETED", "ERROR", "CANCELLED"}


async def _reservation_recorded(worker: Any, job: Dict[str, Any]) -> bool:
    """Company recovery finds a Task only through the run id its reservation recorded."""
    try:
        task = await _call(worker._company_db, "get_task", job["payload"]["company_task_id"])
    except Exception:
        return False
    return task is not None and task.get("job_id") == job["id"]


async def _task_input(
    manager: Any, task: Dict[str, Any], *, accepted_execution: bool = False, approved_pr_repo: Optional[str] = None
) -> str:
    from agno.company.context import _task_context

    # Every executor starts with the brief and the evidence. No wiki page, Goal page, Source credential or
    # other Task reaches it unless whoever coordinates the Task attached it to the Task's context.
    payload: Dict[str, Any] = {"brief": task.get("brief")}
    if task.get("goal_id") is not None and await _call(manager, "get", task["goal_id"]) is None:
        raise LookupError("Goal not found")
    context = await _task_context(manager, task)
    if context is not None:
        payload["context"] = context
    payload["evidence"] = task.get("evidence") or []
    feedback = _review_feedback(task)
    if feedback:
        payload["review_feedback"] = feedback
        # The result the person answered. The session holds the earlier turns; the result is repeated
        # so executors without session history still see what the feedback is about.
        # A queued attempt that was withdrawn left no result: the reply is then given without one.
        previous = task.get("result") or {}
        if previous:
            content = previous.get("content")
            payload["previous_result"] = {
                "status": previous.get("status"),
                "content": content[:4000] if isinstance(content, str) else content,
            }
            if previous.get(NEEDS_INPUT_KEY):
                payload["previous_result"][NEEDS_INPUT_KEY] = previous[NEEDS_INPUT_KEY]
        answered = [entry for entry in _review_replies(task) if entry.get("answers")]
        if answered:
            # The question an earlier attempt asked, with the answer a person gave to that attempt.
            payload["answered_question"] = {
                "question": answered[-1]["answers"]["question"],
                "answer": answered[-1]["reason"],
            }
    # Only the authorized execution route supplies this flag; a Task dictionary
    # or its brief alone does not establish acceptance.
    if accepted_execution:
        scope = "Preserve the brief's scope and restrictions; acceptance grants no additional permissions."
        if approved_pr_repo:
            scope = (
                f"The person approved delivering this change as a PR in {approved_pr_repo} only. "
                "Respect any narrower limits in the brief and company rules. Verify the target, investigate, "
                "implement, test and review the change. Push a dedicated branch and open or update its PR "
                "without asking again. Address in-scope CI failures and review feedback available during this run. "
                "Return the verified PR URL, summary and test results. Never merge or deploy."
            )
        payload["execution_context"] = {
            "stage": "accepted_task_execution",
            "task_id": task["id"],
            "instructions": (
                "Execute this accepted Task and return its deliverable with verification evidence. "
                "This is execution, not a request to acknowledge or propose the Task. "
                "This Task has been started: any line about waiting until someone starts the Task is met. "
                f"{scope} "
                "If instructions conflict or the work cannot be completed within those bounds, "
                "report the precise blocker and what remains undone. "
                "State what you checked and how. If a person must decide before you can continue, "
                "end with your recommendation and the one question they need to answer."
                + (
                    " This continues the same Task: act on review_feedback, a person's reply to "
                    + ("previous_result." if "previous_result" in payload else "its last attempt.")
                    + (
                        " answered_question holds the question an earlier attempt asked and the person's answer."
                        if "answered_question" in payload
                        else ""
                    )
                    if feedback
                    else ""
                )
            ),
        }
    return json.dumps(payload, ensure_ascii=False)


def _review_feedback(task: Dict[str, Any]) -> Optional[str]:
    """What people said when they returned the Task to Ready after an attempt, oldest first, until an
    attempt reaches review again.

    A return from review answers a result. A return from In progress is a reply only when it
    answered a run that failed or was cancelled, which its entry records as ended_run: the same move
    withdraws a queued attempt, and the reason of that is a note. A return to Backlog withdraws the
    acceptance, and the work that is accepted next still starts with the earlier replies. A run that failed
    or was cancelled also moves the Task to review, with ended_run on that entry: it acted on no reply,
    so the replies are kept for the next attempt.

    A change of executor starts the work again from the brief. The replies before it answered
    another executor's results, and the reason recorded with the change says why the work changed
    hands: it is a note for people who read the Task's history, never an instruction to the new
    executor.
    """
    return "\n\n".join(entry["reason"] for entry in _review_replies(task)) or None


def _review_replies(task: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The history entries whose reasons are the review feedback of the Task's next attempt, oldest first."""
    replies: List[Dict[str, Any]] = []
    for entry in task.get("transitions") or []:
        origin, target = entry.get("from"), entry.get("target")
        # Returning Ready work to review on the board leaves its reply for the next attempt.
        finished_attempt = origin == "in_progress" and target == "in_review" and not entry.get("ended_run")
        if entry.get("worker_changed") or finished_attempt:
            replies = []
        elif target == "ready" and (origin == "in_review" or (origin == "in_progress" and entry.get("ended_run"))):
            if entry.get("reason"):
                replies.append(entry)
    return replies


_RUN_TOOLS = {"run_agent": "agent", "run_team": "team", "run_workflow": "workflow"}

# How a run tool words a run that was not allowed: a permission the caller lacks, the Task's acceptance,
# or the runner's limit on nested runs. Every other error is a run that failed.
_NOT_ALLOWED = ("Permission required", "The policy that accepted this Task does not allow", "Refusing to dispatch")


def _invoked_components(run: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The agents, teams and workflows a run started through the run tools, in call order."""
    invoked: List[Dict[str, Any]] = []
    calls = (run or {}).get("tools")
    if not calls:
        # A run that failed saves no tool list. Its own tool messages hold the same calls.
        calls = [
            {**message, "result": message.get("content")}
            for message in (run or {}).get("messages") or []
            if message.get("role") == "tool" and not message.get("from_history")
        ]
    for tool in calls:
        kind = _RUN_TOOLS.get(tool.get("tool_name"))
        if kind is None:
            continue
        raw = result = tool.get("result")
        if isinstance(result, str):
            try:
                result = json.loads(result)
            except ValueError:
                result = None
        result = result if isinstance(result, dict) else {}
        requested = (tool.get("tool_args") or {}).get(kind + "_id")
        entry = {"type": kind, "id": result.get(kind + "_id") or requested}
        if result.get("run_id"):
            entry["run_id"] = result["run_id"]
        if result.get("error") or tool.get("tool_call_error"):
            entry["status"] = "REFUSED" if str(result.get("error") or raw).startswith(_NOT_ALLOWED) else "FAILED"
        else:
            entry["status"] = result.get("status")
        invoked.append(entry)
    return invoked


# The tool Mini Agent calls in a Task run to ask a person a question and end the attempt.
ASK_A_PERSON_TOOL = "ask_a_person"
_QUESTION_LENGTH = 1000


def _needs_input(task: Dict[str, Any], run: Optional[Dict[str, Any]], invoked: List[Dict[str, Any]]) -> Optional[str]:
    """The question a completed Mini Agent Task run left for a person, or None when it left none.

    It is the question the run asked with its tool. A run that asked none and started a component that
    paused is waiting on a person too, and says so. Runs of every other executor are not read.
    """
    if (task.get("executor_type"), task.get("executor_id")) != ("agent", MINI_AGENT_ID):
        return None
    for call in reversed((run or {}).get("tools") or []):
        # A call that failed, such as one with an argument missing, ended the run too: its question is kept.
        if call.get("tool_name") == ASK_A_PERSON_TOOL:
            question = str((call.get("tool_args") or {}).get("question") or "").strip()
            if question:
                return question[:_QUESTION_LENGTH]
    paused = [entry for entry in invoked if entry.get("status") == "PAUSED"]
    if paused:
        return (
            f"The {paused[-1]['type']} {paused[-1]['id']} paused for a person's confirmation, which it cannot "
            "get inside a Task run. How should this work go on?"
        )
    return None


def _validate_executor_tools(component: Any) -> None:
    from agno.tools.scheduler import SchedulerTools

    pending = [component]
    seen = set()
    while pending:
        item = pending.pop()
        if item is None or id(item) in seen:
            continue
        seen.add(id(item))
        for tool in getattr(item, "tools", None) or []:
            if isinstance(tool, SchedulerTools) or isinstance(getattr(tool, "__self__", None), SchedulerTools):
                raise ValueError("Company executors cannot hold SchedulerTools")
        for name in ("members", "steps"):
            children = getattr(item, name, None)
            if isinstance(children, (list, tuple)):
                pending.extend(children)
        for name in ("agent", "team", "executor"):
            child = getattr(item, name, None)
            if child is not None:
                pending.append(child)


class _ExecutorAuthorization(RunAuthorization):
    """Attenuate the caller's authority for Company execution and its delegation.

    task_id names the accepted Task this run executes. The queue sets it from the claimed job.
    run_components bounds what the run tools may run in that Task: None leaves it to the saved permissions
    of the person who accepted and the starter's permissions, and a list admits only the (type, id) pairs in it.
    acceptance preserves the accepting person's component-run permissions through delegation and resume.
    goal_id is the Goal of that Task. The queue sets it, and Goal-scoped writes and Source reads
    refuse another Goal.
    """

    def __init__(self, original: Optional[RunAuthorization], task_id: Optional[str] = None):
        from agno.os.auth import _default_authorization_provider
        from agno.os.authz.provider import AuthorizationContext

        self.original = original
        self.task_id = task_id
        self.run_components: Optional[List[Tuple[str, str]]] = []
        self.acceptance: Optional[RunAuthorization] = (
            original.acceptance if isinstance(original, _ExecutorAuthorization) else None
        )
        self.goal_id: Optional[str] = original.goal_id if isinstance(original, _ExecutorAuthorization) else None
        super().__init__(
            original.provider if original else _default_authorization_provider(),
            original.context if original else AuthorizationContext(),
            service_account=original.service_account if original else False,
            enforce_tools=True,
            saved=original.saved if original else False,
        )

    def require(self, resource: str, action: str, resource_id: Optional[str] = None) -> None:
        if resource == "schedules" and action != "read":
            raise PermissionError("Company executors cannot change schedules")
        if self.original is not None:
            self.original.require(resource, action, resource_id)
        if self.acceptance is not None and resource in {"agents", "teams", "workflows"} and action == "run":
            self.acceptance.require(resource, action, resource_id)

    async def arequire(self, resource: str, action: str, resource_id: Optional[str] = None) -> None:
        if resource == "schedules" and action != "read":
            raise PermissionError("Company executors cannot change schedules")
        if self.original is not None:
            await self.original.arequire(resource, action, resource_id)
        if self.acceptance is not None and resource in {"agents", "teams", "workflows"} and action == "run":
            await self.acceptance.arequire(resource, action, resource_id)

    def snapshot(self) -> Dict[str, Any]:
        snapshot = {
            **super().snapshot(),
            "company_executor": True,
            "company_task_id": self.task_id,
            "company_goal_id": self.goal_id,
        }
        if self.acceptance is not None:
            snapshot["company_acceptance"] = self.acceptance.snapshot()
        return snapshot


def _mount_executors(os: Any) -> None:
    """Expose registry executors through the normal routes when Company is enabled."""
    if os.registry is None:
        return
    for resource in ("agents", "teams", "workflows"):
        served = list(getattr(os, resource) or [])
        by_id = {getattr(component, "id", None): component for component in served}
        for component in getattr(os.registry, resource):
            component_id = getattr(component, "id", None)
            if component_id in RESERVED_MANAGER_IDS:
                continue
            if component_id in by_id:
                if by_id[component_id] is not component:
                    raise ValueError("Company requires one executor per registered type and id")
            else:
                try:
                    _validate_executor_tools(component)
                except ValueError:
                    continue
                served.append(component)
        setattr(os, resource, served)
