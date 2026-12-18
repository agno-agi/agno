"""MCP tasks (the io.modelcontextprotocol/tasks extension) for MCPTools, built on fastmcp-tasks."""

import asyncio
from contextvars import ContextVar
from dataclasses import replace
from typing import Any, Callable, Dict, Optional, Tuple

from agno.tools.call_updates import report_tool_call_update
from agno.utils.log import log_debug, log_warning

MCP_TASKS_INSTALL_HINT = "`fastmcp-tasks` not installed. Please install using `pip install 'agno[mcp-tasks]'`"

# How often a running task checks whether its Agno run was cancelled.
_CANCEL_CHECK_SECONDS = 1.0

# How many times a failed tasks/get is sent before the task is cancelled, and the pause between tries.
_POLL_ATTEMPTS = 3
_POLL_RETRY_DELAY_SECONDS = 1.0

# How long to wait for the server to acknowledge tasks/cancel.
_CANCEL_REQUEST_TIMEOUT_SECONDS = 5.0

# The Agno run making the current MCP tool call, so its task stops when the run is cancelled.
current_run_id: ContextVar[Optional[str]] = ContextVar("agno_mcp_current_run_id", default=None)


async def _cancel_on_server(session: Any, task_id: str) -> None:
    """Send tasks/cancel, logging instead of raising: the caller is already ending the task."""
    import mcp_types
    from fastmcp_tasks.client_models import CancelTaskRequest, CancelTaskRequestParams

    try:
        await session.send_request(
            CancelTaskRequest(params=CancelTaskRequestParams(task_id=task_id)),
            mcp_types.Result,
            request_read_timeout_seconds=_CANCEL_REQUEST_TIMEOUT_SECONDS,
        )
        log_debug(f"Cancelled MCP task {task_id}")
    except Exception as e:
        log_warning(f"Could not cancel MCP task {task_id}: {e}")


class _TaskReporter:
    """Reports a task's status to the run as the server reports it: once when created, then when a poll finds news."""

    def __init__(self) -> None:
        self.task: Optional[Dict[str, Any]] = None
        self._last: Optional[Tuple[Any, Any]] = None

    def seen(self, result: Any) -> None:
        """A task result from the server: reported when its status or status message changed."""
        if getattr(result, "task_id", None) is None or getattr(result, "status", None) is None:
            return
        self.task = {
            "task_id": result.task_id,
            "status": result.status,
            "status_message": getattr(result, "status_message", None),
            "poll_interval_ms": getattr(result, "poll_interval_ms", None),
            "created_at": getattr(result, "created_at", None),
            "last_updated_at": getattr(result, "last_updated_at", None),
        }
        self._report()

    def _report(self) -> None:
        assert self.task is not None
        current = (self.task["status"], self.task["status_message"])
        # An unchanged poll is not news
        if current != self._last:
            self._last = current
            report_tool_call_update(self.task)


class _RequestTimeoutCappedSession:
    """Forwards to a session, capping each request's read timeout at the request timeout.

    A failed tasks/get is sent again while the task budget lasts: one slow poll must not cancel a
    task. tasks/get only reads the task, so repeating it is safe; tasks/update is not repeated.
    """

    def __init__(self, session: Any, cap: Optional[float], reporter: Optional[_TaskReporter] = None) -> None:
        self._session = session
        self._cap = cap
        self._reporter = reporter

    def __getattr__(self, name: str) -> Any:
        return getattr(self._session, name)

    async def send_request(
        self, *args: Any, request_read_timeout_seconds: Optional[float] = None, **kwargs: Any
    ) -> Any:
        request = args[0] if args else kwargs.get("request")
        if getattr(request, "method", None) != "tasks/get":
            return await self._send(args, request_read_timeout_seconds, kwargs)
        loop = asyncio.get_running_loop()
        # fastmcp-tasks passes the task budget left as this request's timeout
        deadline = None if request_read_timeout_seconds is None else loop.time() + request_read_timeout_seconds
        for attempt in range(1, _POLL_ATTEMPTS + 1):
            remaining = None if deadline is None else deadline - loop.time()
            try:
                result = await self._send(args, remaining, kwargs)
            except Exception as e:
                left = None if deadline is None else deadline - loop.time()
                if attempt == _POLL_ATTEMPTS or (left is not None and left <= _POLL_RETRY_DELAY_SECONDS):
                    raise
                log_debug(f"MCP tasks/get failed (attempt {attempt} of {_POLL_ATTEMPTS}), retrying: {e}")
                await asyncio.sleep(_POLL_RETRY_DELAY_SECONDS)
                continue
            if self._reporter is not None:
                self._reporter.seen(result)
            return result

    async def _send(self, args: Any, timeout: Optional[float], kwargs: Any) -> Any:
        if self._cap is not None:
            timeout = self._cap if timeout is None else min(self._cap, timeout)
        return await self._session.send_request(*args, request_read_timeout_seconds=timeout, **kwargs)


def build_tasks_extension(
    elicitation_handler: Optional[Callable[..., Any]], task_timeout_seconds: float, request_timeout_seconds: float
) -> Any:
    """Build the client tasks extension for one MCPTools.

    It waits up to ``task_timeout_seconds`` for a task, while each tasks/get and tasks/update keeps
    the request timeout. It sends tasks/cancel when the wait ends early: on that timeout, when the
    Agno run is cancelled, or when the call is cancelled.

    A running task checks once a second whether its Agno run was cancelled, so a cancelled run
    stops its task within about a second. With a Redis cancellation manager that is one Redis
    read per second for each running task.
    """
    try:
        from fastmcp_tasks.client import TasksClientExtension
    except ModuleNotFoundError:
        raise ImportError(MCP_TASKS_INSTALL_HINT)

    from fastmcp import Client
    from fastmcp.client.elicitation import create_elicitation_callback

    from agno.run.cancel import araise_if_cancelled

    # Both are private to fastmcp: refuse a release that renamed them instead of silently losing
    # task_timeout_seconds and tasks/cancel, or advertising tasks from every toolkit
    if not hasattr(TasksClientExtension, "_resolve_task") or not hasattr(Client, "_auto_internal_extensions"):
        raise ImportError(
            "This fastmcp-tasks release is not supported by MCPTools. "
            "Please install a supported version using `pip install 'agno[mcp-tasks]'`"
        )

    # The extension calls the SDK-level callback, as fastmcp's Client does
    elicitation_callback = create_elicitation_callback(elicitation_handler) if elicitation_handler else None

    class AgnoTasksClientExtension(TasksClientExtension):
        async def _resolve_task(self, create_result: Any, ctx: Any) -> Any:
            task_id = create_result.task_id
            log_debug(f"MCP tool '{ctx.tool_name}' is running as task {task_id}")
            # fastmcp-tasks gives each request the whole remaining budget, so cap them at the request timeout.
            # Some fastmcp versions (4.0.2) leave ctx.read_timeout_seconds unset for a call on the client default.
            cap = request_timeout_seconds
            if ctx.read_timeout_seconds is not None:
                cap = min(cap, ctx.read_timeout_seconds)
            # The run streams the task's status as it changes
            reporter = _TaskReporter()
            reporter.seen(create_result)
            task_ctx = replace(
                ctx,
                session=_RequestTimeoutCappedSession(ctx.session, cap, reporter),
                read_timeout_seconds=task_timeout_seconds,
            )
            drive = asyncio.ensure_future(super()._resolve_task(create_result, task_ctx))
            run_id = current_run_id.get()
            try:
                while True:
                    done, _ = await asyncio.wait({drive}, timeout=_CANCEL_CHECK_SECONDS)
                    if done:
                        return drive.result()
                    if run_id is not None:
                        await araise_if_cancelled(run_id)
            except BaseException:
                # Covers the task timeout, a cancelled Agno run and a cancelled call
                if not drive.done():
                    drive.cancel()
                # The task keeps the last status the server reported: a cancel the server did not confirm is
                # not one, and the run's or the call's own outcome shows the client stopped waiting
                await asyncio.shield(_cancel_on_server(ctx.session, task_id))
                raise

    return AgnoTasksClientExtension(elicitation_callback)
