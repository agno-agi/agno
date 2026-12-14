"""Serve AgentOS runs as MCP tasks (the io.modelcontextprotocol/tasks extension).

A client that opts in gets a task id for a run tool call at once, while the run goes on as a
background run: on the durable queue when one is configured, else on the accepting process, as
REST background runs do. tasks/get reads the stored run and tasks/cancel cancels it, so any worker
that shares the database can answer, and no task state lives outside the run itself.
"""

import base64
import binascii
import json
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, Literal, Optional, Sequence

from fastmcp.server.extensions import MethodBinding, ServerExtension, read_client_extension_settings
from fastmcp.utilities.tasks import TASKS_EXTENSION_ID
from mcp.shared.exceptions import MCPError
from mcp_types import INVALID_PARAMS, RequestParams, Result
from mcp_types.version import MODERN_PROTOCOL_VERSIONS
from pydantic import BaseModel, ConfigDict, Field

TaskStatus = Literal["working", "input_required", "completed", "failed", "cancelled"]

# How often a client is asked to poll, in milliseconds
POLL_INTERVAL_MS = 2000

# A client that calls a tasks method without declaring the extension (SEP-2663)
MISSING_REQUIRED_CLIENT_CAPABILITY = -32021

_HANDLE_VERSION = 1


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

    # Only agent runs are tasks: a hand-built id for a team or workflow run is not found
    component_type: Literal["agents"]
    component_id: str
    session_id: str
    run_id: str

    def encode(self) -> str:
        data = {
            "v": _HANDLE_VERSION,
            "type": self.component_type,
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
            if not isinstance(data, dict) or data.get("v") != _HANDLE_VERSION or data.get("type") != "agents":
                raise ValueError
            return cls(str(data["type"]), str(data["id"]), str(data["session"]), str(data["run"]))  # type: ignore[arg-type]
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
            MethodBinding(method="tasks/get", params_type=GetTaskParams, handler=self._handle_get, protocol_versions=versions),
            MethodBinding(
                method="tasks/cancel", params_type=GetTaskParams, handler=self._handle_cancel, protocol_versions=versions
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
