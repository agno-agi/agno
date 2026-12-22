"""Serve AgentOS runs as MCP tasks (the io.modelcontextprotocol/tasks extension).

A client that opts in gets a task id for a run tool call at once, while the run goes on as a
background run: on the durable queue when one is configured, else on the accepting process, as
REST background runs do. tasks/get reads the stored run and tasks/cancel cancels it, so any worker
that shares the database can answer, and no task state lives outside the run itself.
"""

import asyncio
import base64
import binascii
import json
import logging
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, Iterator, List, Literal, Optional, Sequence, Tuple

from fastmcp.exceptions import ToolError
from fastmcp.server.extensions import MethodBinding, ServerExtension, read_client_extension_settings
from fastmcp.utilities.tasks import TASKS_EXTENSION_ID
from mcp.shared.exceptions import MCPError
from mcp_types import INVALID_PARAMS, RequestParams, Result
from mcp_types.version import MODERN_PROTOCOL_VERSIONS
from pydantic import BaseModel, ConfigDict, Field

from agno.db.base import ComponentType
from agno.os import mcp_elicitation
from agno.os.mcp_elicitation import path_segment
from agno.os.mcp_results import build_run_tool_result
from agno.os.services import runs as run_service
from agno.run.base import RunStatus

if TYPE_CHECKING:
    from agno.os.app import AgentOS

logger = logging.getLogger(__name__)

TaskStatus = Literal["working", "input_required", "completed", "failed", "cancelled"]

# How often a client is asked to poll, in milliseconds
POLL_INTERVAL_MS = 2000

# A client that calls a tasks method without declaring the extension (SEP-2663)
MISSING_REQUIRED_CLIENT_CAPABILITY = -32021

_HANDLE_VERSION = 1

# The components a task can run. A task id names its component by REST path segment ("agents"), as ids already
# handed out do; queue tickets and messages use the enum's value ("agent")
_TASK_COMPONENTS = (ComponentType.AGENT, ComponentType.TEAM, ComponentType.WORKFLOW)

# How many declined questions a worker remembers before it forgets the oldest
_DECLINED_LIMIT = 1024

# Questions a task's user declined, by run id and pause id. A workflow step that needs an answer stays paused
# when its question is declined, so the task stops asking it and hands the run to continue_run. Kept in memory
# on this worker only, never written to the run: a poll another worker serves, or one after a restart, asks again
_declined: "OrderedDict[Tuple[str, str], None]" = OrderedDict()


def _remember_declined(run_id: str, pause_ids: List[str]) -> None:
    for pause_id in pause_ids:
        _declined[(run_id, pause_id)] = None
        _declined.move_to_end((run_id, pause_id))
    while len(_declined) > _DECLINED_LIMIT:
        _declined.popitem(last=False)


def _was_declined(run_id: str, asked: List[Any]) -> bool:
    return any((run_id, requirement.id) in _declined for requirement, _, _ in asked)


class _TaskFields(BaseModel):
    """The task fields every task result carries."""

    model_config = ConfigDict(populate_by_name=True)

    task_id: str = Field(serialization_alias="taskId")
    status: TaskStatus
    created_at: str = Field(serialization_alias="createdAt")
    last_updated_at: str = Field(serialization_alias="lastUpdatedAt")
    # Required but nullable: runs are stored until deleted, so a task does not expire on its own
    ttl_ms: Optional[int] = Field(serialization_alias="ttlMs")
    status_message: Optional[str] = Field(default=None, serialization_alias="statusMessage")
    poll_interval_ms: Optional[int] = Field(default=POLL_INTERVAL_MS, serialization_alias="pollIntervalMs")


class CreateTaskResult(_TaskFields):
    """What a run tool call returns when it runs as a task."""

    result_type: Literal["task"] = Field(default="task", serialization_alias="resultType")


class GetTaskResult(_TaskFields):
    """tasks/get: the task, with its result, error or questions."""

    result_type: Literal["complete"] = Field(default="complete", serialization_alias="resultType")
    result: Optional[Dict[str, Any]] = None
    error: Optional[Dict[str, Any]] = None
    input_requests: Optional[Dict[str, Any]] = Field(default=None, serialization_alias="inputRequests")


class UpdateTaskResult(Result):
    result_type: Literal["complete"] = Field(default="complete", serialization_alias="resultType")


class CancelTaskResult(Result):
    result_type: Literal["complete"] = Field(default="complete", serialization_alias="resultType")


class GetTaskParams(RequestParams):
    task_id: str = Field(alias="taskId")


class UpdateTaskParams(RequestParams):
    task_id: str = Field(alias="taskId")
    input_responses: Dict[str, Any] = Field(alias="inputResponses")


@dataclass(frozen=True)
class TaskHandle:
    """The run a task id names. Every tasks method checks the caller may reach it, as cancel_run does."""

    component_type: ComponentType
    component_id: str
    session_id: str
    run_id: str

    def encode(self) -> str:
        data = {
            "v": _HANDLE_VERSION,
            "type": path_segment(self.component_type),
            "id": self.component_id,
            "session": self.session_id,
            "run": self.run_id,
        }
        raw = json.dumps(data, separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    @classmethod
    def decode(cls, task_id: str) -> "TaskHandle":
        try:
            raw = base64.urlsafe_b64decode(task_id + "=" * (-len(task_id) % 4))
            data = json.loads(raw)
            # Any JSON decodes: only an object can be a handle
            if not isinstance(data, dict) or data.get("v") != _HANDLE_VERSION:
                raise ValueError
            component_type = next((c for c in _TASK_COMPONENTS if path_segment(c) == data.get("type")), None)
            if component_type is None:
                raise ValueError
            return cls(component_type, str(data["id"]), str(data["session"]), str(data["run"]))
        except (binascii.Error, ValueError, KeyError, TypeError, UnicodeDecodeError):
            raise task_not_found(task_id) from None


def task_not_found(task_id: str) -> MCPError:
    """One error for a missing, malformed or unreachable task, so ids cannot be probed."""
    return MCPError(code=INVALID_PARAMS, message=f"Task {task_id} not found")


def iso_time(epoch: Optional[float]) -> str:
    moment = datetime.fromtimestamp(epoch, tz=timezone.utc) if epoch else datetime.now(timezone.utc)
    return moment.isoformat()


@dataclass
class TaskSlot:
    """Set for a tool call the client asked to run as a task; the tool fills ``created`` when it does."""

    created: Optional[CreateTaskResult] = None


_requested: ContextVar[Optional[TaskSlot]] = ContextVar("agno_mcp_task_requested", default=None)


def requested_task() -> Optional[TaskSlot]:
    """The slot of the current tool call when its client asked for a task, else None."""
    return _requested.get()


TaskMethod = Callable[[Any, Any], Awaitable[BaseModel]]


class AgentOSTasks(ServerExtension):
    """The tasks extension, served from AgentOS runs instead of a separate task engine."""

    identifier = TASKS_EXTENSION_ID

    def __init__(self, get: TaskMethod, cancel: TaskMethod, update: Optional[TaskMethod] = None):
        self._get = get
        self._cancel = cancel
        self._update = update

    def methods(self) -> Sequence[MethodBinding]:
        versions = frozenset(MODERN_PROTOCOL_VERSIONS)
        bindings = [
            MethodBinding(
                method="tasks/get", params_type=GetTaskParams, handler=self._handle_get, protocol_versions=versions
            ),
            MethodBinding(
                method="tasks/cancel",
                params_type=GetTaskParams,
                handler=self._handle_cancel,
                protocol_versions=versions,
            ),
        ]
        if self._update is not None:
            bindings.append(
                MethodBinding(
                    method="tasks/update",
                    params_type=UpdateTaskParams,
                    handler=self._handle_update,
                    protocol_versions=versions,
                )
            )
        return bindings

    @staticmethod
    def _require_capability(ctx: Any) -> None:
        if read_client_extension_settings(ctx, TASKS_EXTENSION_ID) is None:
            raise MCPError(
                code=MISSING_REQUIRED_CLIENT_CAPABILITY,
                message=f"This request targets the tasks extension ({TASKS_EXTENSION_ID}); the client did not declare it.",
            )

    async def _handle_get(self, ctx: Any, params: GetTaskParams) -> BaseModel:
        self._require_capability(ctx)
        return await self._get(ctx, params)

    async def _handle_cancel(self, ctx: Any, params: GetTaskParams) -> BaseModel:
        self._require_capability(ctx)
        return await self._cancel(ctx, params)

    async def _handle_update(self, ctx: Any, params: UpdateTaskParams) -> BaseModel:
        self._require_capability(ctx)
        assert self._update is not None
        return await self._update(ctx, params)

    async def intercept_tool_call(self, params: Any, context: Any, call_next: Any) -> Any:
        """Mark a call the client asked to run as a task; the tool decides whether it can."""
        try:
            tool = await context.fastmcp.get_tool(params.name)
        except Exception:
            tool = None
        request_context = context.request_context
        opted_in = (
            tool is not None
            and tool.task_config.supports_tasks()
            and request_context is not None
            and request_context.protocol_version in MODERN_PROTOCOL_VERSIONS
            and context.client_extension_settings(TASKS_EXTENSION_ID) is not None
        )
        if not opted_in:
            return await call_next()
        slot = TaskSlot()
        token = _requested.set(slot)
        try:
            outcome = await call_next()
        finally:
            _requested.reset(token)
        # A tool that could not run as a task (no stored runs, say) answered as an ordinary call
        return slot.created if slot.created is not None else outcome


# ---------------------------------------------------------------------------
# Serving tasks: starting a run as a task, and tasks/get, tasks/update, tasks/cancel
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TaskDeps:
    """The helpers tasks share with the AgentOS MCP run tools, passed in so this module never imports them."""

    continue_once: Callable[..., Awaitable[Any]]
    detached_trace_context: Callable[[], Any]
    elicits_paused_runs: Callable[["AgentOS"], bool]
    enforce_run_continuation_allowed: Callable[..., Awaitable[Any]]
    forwarded_auth_token: Callable[[], Optional[str]]
    is_continuing: Callable[[str], bool]
    keep_until_done: Callable[[Any], Any]
    request_state: Callable[[], Any]
    require_tool_scopes: Callable[..., Awaitable[bool]]
    resolve_run_component: Callable[..., Awaitable[Any]]
    run_is_stored: Callable[[Any], bool]
    scoped_caller_user_id: Callable[[], Optional[str]]


def _registry(os: "AgentOS", component_type: ComponentType) -> Any:
    """The agents, teams or workflows the AgentOS serves, as the durable queue re-resolves them."""
    return {ComponentType.AGENT: os.agents, ComponentType.TEAM: os.teams, ComponentType.WORKFLOW: os.workflows}[
        component_type
    ]


async def start_run_task(
    deps: "TaskDeps",
    os: "AgentOS",
    component_type: ComponentType,
    component_id: str,
    component: Any,
    message: str,
    user_id: Optional[str],
    session_id: str,
) -> "Optional[CreateTaskResult]":
    """Start an agent's, team's or workflow's run as a background run and name it as a task, or None when it cannot be one.

    The run takes the path a REST background run takes: a ticket on the durable queue when one is
    configured and can re-resolve the component, else the accepting process. The queue stamps the
    caller's authorization on the ticket, so the worker that runs it acts for the same caller.
    """
    from agno.agent.agent import Agent
    from agno.os.job_queue import (
        _new_queued_run_id,
        aaccept_queued_run,
        component_is_queueable,
        get_active_queue_worker,
        payload_is_queueable,
        resolve_queue_scope,
    )

    from agno.team.team import Team
    from agno.workflow.workflow import Workflow

    # Only a stored run can be read by a later tasks/get
    expected: Any = {ComponentType.AGENT: Agent, ComponentType.TEAM: Team, ComponentType.WORKFLOW: Workflow}[
        component_type
    ]
    if not isinstance(component, expected) or not deps.run_is_stored(component):
        return None
    registry = _registry(os, component_type)
    queue_worker = get_active_queue_worker()
    payload: Dict[str, Any] = {"input": message, "kwargs": {}}
    if (
        queue_worker is not None
        and component_is_queueable(component, component_id, registry, os.db)
        and payload_is_queueable(payload)
    ):
        run_id = _new_queued_run_id()
        payload["scope"] = resolve_queue_scope(
            component_id,
            registry,
            os.db,
            deps.scoped_caller_user_id(),
            None,
            state=deps.request_state(),
            context_user_id=user_id,
            session_id=session_id,
        )
        # The task id is handed out only for an accepted ticket
        accepted = await aaccept_queued_run(
            queue_worker,
            component,
            component_type.value,
            getattr(component, "id", None) or component_id,
            run_id=run_id,
            session_id=session_id,
            user_id=user_id,
            payload=payload,
        )
        if not accepted["accepted"]:
            reason = "the job queue is full" if accepted["reason"] == "queue_full" else accepted["reason"]
            raise ToolError(f"The run was not accepted: {reason}. Try again later.")
    else:
        # The background run copies the current trace context: detach it from the tool-call span
        with deps.detached_trace_context():
            run = await component.arun(
                input=message, session_id=session_id, user_id=user_id, stream=False, background=True
            )
        # A background run is created with its id
        run_id = str(run.run_id)  # type: ignore[union-attr]
    now = iso_time(None)
    return CreateTaskResult(
        task_id=TaskHandle(component_type, component_id, session_id, run_id).encode(),
        status="working",
        created_at=now,
        last_updated_at=now,
        ttl_ms=None,
    )


def _call_tool_result(tool_result: Any) -> Dict[str, Any]:
    """A run tool's ToolResult as the CallToolResult a task reports when it completes."""
    import mcp_types

    mcp_result = tool_result.to_mcp_result()
    if isinstance(mcp_result, mcp_types.CallToolResult):
        call_result = mcp_result
    elif isinstance(mcp_result, tuple):
        content, structured_content = mcp_result
        call_result = mcp_types.CallToolResult(content=content, structured_content=structured_content)
    else:
        call_result = mcp_types.CallToolResult(content=mcp_result)
    return call_result.model_dump(by_alias=True, mode="json", exclude_none=True)


async def _stored_run_row(component: Any, handle: "TaskHandle") -> Optional[Dict[str, Any]]:
    """The run's stored row, read once per poll: it holds the update time and the continuation claim."""
    from agno.agents._hitl import db_call

    if not callable(getattr(getattr(component, "db", None), "get_run", None)):
        return None
    try:
        row = await db_call(component.db, "get_run", handle.run_id, deserialize=False)
    except Exception:
        return None
    return row if isinstance(row, dict) else None


def _task_last_updated(row: Optional[Dict[str, Any]], run: Any) -> str:
    """When the run last changed, from its stored row: a poll that finds nothing new reports the same time."""
    stamp = row.get("updated_at") if row else None
    return iso_time(stamp or getattr(run, "created_at", None))


def _handed_off_message(handle: "TaskHandle", on_queue: bool, declined: bool = False) -> str:
    """How to continue a pause the task cannot ask about, or no longer asks: everything the continue call needs."""
    pause = (
        "The user declined the run's question, so the run stays paused and this task does not ask it again. "
        "Continue the run with the answer, and this task completes with its result. "
        if declined
        else "The run is paused for something this task cannot ask about, such as an admin approval or an "
        "external tool result. Resolve it, then continue the run, and this task completes with its result. "
    )
    # Each continue route takes its own field: an agent's tool calls, a team's or a workflow's requirements
    field = {
        ComponentType.AGENT: "tools holding the resolved tool calls",
        ComponentType.TEAM: "requirements holding the resolved requirements",
        ComponentType.WORKFLOW: "step_requirements holding the resolved step requirements",
    }[handle.component_type]
    rest = (
        f"POST /{path_segment(handle.component_type)}/{handle.component_id}/runs/{handle.run_id}/continue with session_id "
        f"{handle.session_id}, background=true and {field} (an approved admin approval needs none)"
    )
    if on_queue:
        # The queue owns a queued run's continuation: continue_run refuses it, the REST route requeues it
        return pause + f"It runs on the durable queue, so continue it over REST: {rest}."
    return pause + (
        f"Call continue_run with {handle.component_type.value}_id {handle.component_id}, run_id "
        f"{handle.run_id}, session_id "
        f"{handle.session_id} and requirements holding the resolved requirements (for an external tool, its "
        f"result), or over REST: {rest}."
    )


async def _ticket_status(run_id: str) -> Optional[str]:
    """The status of the run's durable queue ticket, or None when it has none."""
    from agno.os.job_queue import get_active_queue_worker

    queue_worker = get_active_queue_worker()
    if queue_worker is None:
        return None
    try:
        job = await queue_worker.store.get_job(run_id)
    except Exception:
        return None
    return job.get("status") if isinstance(job, dict) else None


def _task_questions(deps: "TaskDeps", os: "AgentOS", component: Any, run: Any) -> Optional[List[Any]]:
    """The questions a paused run asks through its task, or None when it is not asked there.

    A team asks its members' questions too, each naming the member, and a workflow those of an agent or
    team paused inside a step, each naming the step.
    """
    from agno.agent.agent import Agent
    from agno.team.team import Team
    from agno.workflow.workflow import Workflow

    if not isinstance(component, (Agent, Team, Workflow)) or not deps.elicits_paused_runs(os):
        return None
    return mcp_elicitation.questions(run)


def _input_requests(asked: List[Any]) -> Dict[str, Any]:
    """The questions as a task's inputRequests, keyed by requirement id: the task id already names the run."""
    from mcp_types import ElicitRequest, ElicitRequestFormParams

    return {
        requirement.id: ElicitRequest(
            params=ElicitRequestFormParams(message=message, requested_schema=schema)
        ).model_dump(by_alias=True, mode="json", exclude_none=True)
        for requirement, message, schema in asked
    }


def make_task_methods(
    deps: "TaskDeps", os: "AgentOS", result_mode: str, verify_run_ownership: Any, require_published: Any
) -> Dict[str, Any]:
    """tasks/get, tasks/update and tasks/cancel, served from the stored run each task id names."""

    async def reach(task_id: str, method: str, suffix: str) -> Tuple[TaskHandle, Any, Any]:
        """The run a task names, after the checks cancel_run makes.

        A refusal (scopes, ownership, an unpublished or missing component or run) reads as not found, so ids
        cannot be probed. Any other failure, such as a database error, is an internal error the client can retry.
        """
        handle = TaskHandle.decode(task_id)
        try:
            # A hand-built id cannot reach a component this server does not publish
            segment = path_segment(handle.component_type)
            require_published(f"tasks/{method}", segment, handle.component_id)
            path = f"/{segment}/{handle.component_id}/runs/{handle.run_id}{suffix}"
            if method == "GET":
                # A poll asks every few seconds: checked without an audit row; update and cancel are audited
                if not await deps.require_tool_scopes(method, path, check_only=True):
                    raise Exception(f"The caller may not read run {handle.run_id}")
            else:
                await deps.require_tool_scopes(method, path)
            component = await deps.resolve_run_component(
                os,
                segment,
                handle.component_id,
                user_id=None,
                session_id=handle.session_id,
                strict=False,
                published_only=False,
            )
            await verify_run_ownership(component, segment, handle.component_id, handle.session_id, handle.run_id)
            run = await component.aget_run_output(run_id=handle.run_id, session_id=handle.session_id)
        except Exception as e:
            # The checks above refuse with a plain Exception; a failure raises its own type
            if type(e) is Exception:
                logger.debug("Task %s is not reachable: %s", task_id, e)
                raise task_not_found(task_id) from None
            from mcp.shared.exceptions import MCPError
            from mcp_types import INTERNAL_ERROR

            logger.warning("Task %s could not be read: %s", task_id, e, exc_info=True)
            raise MCPError(code=INTERNAL_ERROR, message=f"Task {task_id} could not be read; retry.") from None
        if run is None:
            raise task_not_found(task_id)
        return handle, component, run

    async def get(ctx: Any, params: GetTaskParams) -> GetTaskResult:
        handle, component, run = await reach(params.task_id, "GET", "")
        status = run.status
        row = await _stored_run_row(component, handle)
        fields: Dict[str, Any] = {
            "task_id": params.task_id,
            "created_at": iso_time(getattr(run, "created_at", None)),
            "last_updated_at": _task_last_updated(row, run),
            "ttl_ms": None,
        }
        if status in (RunStatus.pending, RunStatus.running):
            return GetTaskResult(status="working", **fields)
        if status == RunStatus.cancelled:
            return GetTaskResult(status="cancelled", **fields)
        if status == RunStatus.error:
            from mcp_types import INTERNAL_ERROR

            message = str(run.content or "The run failed")
            return GetTaskResult(
                status="failed", status_message=message, error={"code": INTERNAL_ERROR, "message": message}, **fields
            )
        if status == RunStatus.paused:
            # An accepted answer is already queued, or this worker is continuing the run: it is stored as
            # paused until the continuation saves it, so the task reports it working instead of asking again
            ticket = await _ticket_status(handle.run_id)
            if ticket in ("queued", "running") or deps.is_continuing(handle.run_id):
                return GetTaskResult(status="working", **fields)
            asked = _task_questions(deps, os, component, run)
            if asked is not None and _was_declined(handle.run_id, asked):
                handoff = _handed_off_message(handle, on_queue=ticket is not None, declined=True)
                return GetTaskResult(status="working", status_message=handoff, **fields)
            if asked is not None:
                return GetTaskResult(status="input_required", input_requests=_input_requests(asked), **fields)
            # Not this client's to answer (an admin approval, say): the run, and so the task, goes on
            # once it is continued, so the task is not finished and never reports a stale result
            handoff = _handed_off_message(handle, on_queue=ticket is not None)
            return GetTaskResult(status="working", status_message=handoff, **fields)
        result = _call_tool_result(build_run_tool_result(run, result_mode))
        return GetTaskResult(status="completed", result=result, **fields)

    async def update(ctx: Any, params: UpdateTaskParams) -> UpdateTaskResult:
        """Answer a paused run's questions and continue it, once: a stale or repeated answer changes nothing."""
        import mcp_types

        handle, component, run = await reach(params.task_id, "POST", "/continue")
        if run.status != RunStatus.paused:
            return UpdateTaskResult()
        # The gate continue_run applies: a run awaiting an admin's approval is not the caller's to resume
        try:
            await deps.enforce_run_continuation_allowed(os.db, handle.run_id)
        except Exception as e:
            from mcp.shared.exceptions import MCPError
            from mcp_types import INVALID_REQUEST

            raise MCPError(code=INVALID_REQUEST, message=str(e)) from None
        # The questions come from the run as stored: an answer applies only to the pause it answers
        asked = _task_questions(deps, os, component, run)
        if asked is None:
            return UpdateTaskResult()
        # Every question is answered in one update: an answer that cannot be used is an error, never a silent OK
        asked_ids = [requirement.id for requirement, _, _ in asked]
        problems = []
        responses = {}
        for key, value in (params.input_responses or {}).items():
            if key not in asked_ids:
                problems.append(f"{key!r} is not one of this task's questions")
                continue
            try:
                reply = mcp_types.ElicitResult.model_validate(value)
            except Exception:
                problems.append(f"the answer to {key!r} is not an accept, decline or cancel reply")
                continue
            # A task left paused asks again at the next poll: a dismissed question is declined, never re-asked
            responses[key] = reply.model_copy(update={"action": "decline"}) if reply.action == "cancel" else reply
        problems += [f"{key!r} is not answered" for key in asked_ids if key not in (params.input_responses or {})]
        if not problems and not mcp_elicitation.apply_responses(asked, responses):
            # Declines and cancels resolve their question: only an accept that misses fields is left
            problems = [
                f"the answer to {requirement.id!r} does not fill its form"
                for requirement, _, _ in asked
                if responses[requirement.id].action == "accept" and not requirement.is_resolved()
            ]
            if not problems:
                # A declined question the run still waits on (a workflow step's form) is not asked again here
                _remember_declined(
                    handle.run_id,
                    [
                        requirement.id
                        for requirement, _, _ in asked
                        if responses[requirement.id].action == "decline" and not requirement.is_resolved()
                    ],
                )
                return UpdateTaskResult()
        if problems:
            from mcp.shared.exceptions import MCPError
            from mcp_types import INVALID_PARAMS

            raise MCPError(code=INVALID_PARAMS, message="Task update not applied: " + "; ".join(problems) + ".")
        with _caller_authorization():
            if await _continue_through_queue(os, component, handle, asked):
                return UpdateTaskResult()
            # Once per worker: a repeated answer waits for the first continuation and changes nothing
            accepted = asyncio.Event()
            continuation = asyncio.ensure_future(
                deps.continue_once(
                    component,
                    handle.run_id,
                    handle.session_id,
                    getattr(run, "user_id", None),
                    mcp_elicitation.answered_requirements(asked),
                    on_accepted=accepted.set,
                )
            )
        # The run goes on after this reply, and tasks/get reports it, whatever happens to this call
        deps.keep_until_done(continuation)
        # Reply once the answer is taken, so a failure before that point is reported instead of acknowledged
        taken = asyncio.ensure_future(accepted.wait())
        try:
            await asyncio.wait({continuation, taken}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            taken.cancel()
        if not accepted.is_set() and continuation.done() and continuation.exception() is not None:
            error = continuation.exception()
            # An answer to a pause the run has left changes nothing, as a repeated answer does
            if isinstance(error, run_service.RunAlreadyContinued):
                return UpdateTaskResult()
            from mcp.shared.exceptions import MCPError
            from mcp_types import INTERNAL_ERROR

            logger.warning("Could not continue run %s: %s", handle.run_id, error)
            raise MCPError(code=INTERNAL_ERROR, message=f"Run {handle.run_id} could not take this answer; retry it.")
        return UpdateTaskResult()

    async def cancel(ctx: Any, params: GetTaskParams) -> CancelTaskResult:
        handle, component, run = await reach(params.task_id, "POST", "/cancel")
        # A finished task keeps its final status
        if run.status in (RunStatus.pending, RunStatus.running, RunStatus.paused):
            await run_service.cancel_component_run(component, handle.run_id, auth_token=deps.forwarded_auth_token())
        return CancelTaskResult()

    return {"get": get, "update": update, "cancel": cancel}


@contextmanager
def _caller_authorization() -> Iterator[None]:
    """Act for the caller of a tasks method, as a tool call does: tasks methods do not pass the tool middleware."""
    from fastmcp.server.dependencies import get_http_request

    from agno.os.authz.run_context import request_authorization
    from agno.run.authorization import authorization_scope

    try:
        request = get_http_request()
    except RuntimeError:
        request = None
    authority = request_authorization(request) if request is not None else None
    with authorization_scope(lambda: authority):
        yield


async def _continue_through_queue(os: "AgentOS", component: Any, handle: "TaskHandle", asked: List[Any]) -> bool:
    """Continue a run that rode the durable queue through its ticket. False when it has no ticket.

    The ticket moves from paused to queued in one atomic step, so a second answer attaches to the
    continuation already accepted instead of running the run again.
    """
    from agno.os.job_queue import (
        acontinue_via_queue,
        component_is_queueable,
        get_active_queue_worker,
        payload_is_queueable,
    )

    queue_worker = get_active_queue_worker()
    if queue_worker is None:
        return False
    # What each REST continue route stores: an agent's resolved tool calls, a team's resolved requirements,
    # which carry the member each one is routed to, and a workflow's step requirements
    payload: Dict[str, Any]
    if handle.component_type == ComponentType.AGENT:
        payload = {"updated_tools": [requirement.tool_execution.to_dict() for requirement, _, _ in asked], "kwargs": {}}
    elif handle.component_type == ComponentType.TEAM:
        payload = {"requirements": mcp_elicitation.answered_requirements(asked), "kwargs": {}}
    else:
        payload = {"step_requirements": mcp_elicitation.answered_requirements(asked)}
    # The checks the REST continue route makes before it requeues a ticket
    registry = _registry(os, handle.component_type)
    if not (component_is_queueable(component, handle.component_id, registry, os.db) and payload_is_queueable(payload)):
        # A run that never rode the queue takes the claim path; one that did is the queue's to continue
        if await _ticket_status(handle.run_id) is None:
            return False
        from mcp.shared.exceptions import MCPError
        from mcp_types import INVALID_REQUEST

        raise MCPError(
            code=INVALID_REQUEST,
            message=f"Run {handle.run_id} runs on the durable queue, but its {handle.component_type.value} "
            "or this answer cannot be queued "
            "now, so it cannot be continued here.",
        )
    outcome = await acontinue_via_queue(
        queue_worker,
        handle.run_id,
        payload,
        component_type=handle.component_type.value,
        component_id=getattr(component, "id", None) or handle.component_id,
    )
    if outcome is None:
        return False
    # A ticket between two legs takes the answer a moment later; one that ended (a cancel) takes none
    if outcome["outcome"] == "settling":
        from mcp.shared.exceptions import MCPError
        from mcp_types import INTERNAL_ERROR

        raise MCPError(code=INTERNAL_ERROR, message=f"Run {handle.run_id} cannot take this answer now; retry it.")
    return True
