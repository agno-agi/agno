"""MCP tasks (the io.modelcontextprotocol/tasks extension) for MCPTools, built on fastmcp-tasks."""

import asyncio
from contextvars import ContextVar
from dataclasses import replace
from typing import Any, Callable, Optional

from agno.utils.log import log_debug, log_warning

MCP_TASKS_INSTALL_HINT = "`fastmcp-tasks` not installed. Please install using `pip install 'agno[mcp-tasks]'`"

# How often a running task checks whether its Agno run was cancelled.
_CANCEL_CHECK_SECONDS = 1.0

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


def build_tasks_extension(elicitation_handler: Optional[Callable[..., Any]], task_timeout_seconds: float) -> Any:
    """Build the client tasks extension for one MCPTools.

    It waits up to ``task_timeout_seconds`` for a task instead of the request timeout, and sends
    tasks/cancel when the wait ends early: on that timeout, when the Agno run is cancelled, or
    when the call is cancelled.
    """
    try:
        from fastmcp_tasks.client import TasksClientExtension
    except ModuleNotFoundError:
        raise ImportError(MCP_TASKS_INSTALL_HINT)

    from fastmcp.client.elicitation import create_elicitation_callback

    from agno.run.cancel import araise_if_cancelled

    # The extension calls the SDK-level callback, as fastmcp's Client does
    elicitation_callback = create_elicitation_callback(elicitation_handler) if elicitation_handler else None

    class AgnoTasksClientExtension(TasksClientExtension):
        async def _resolve_task(self, create_result: Any, ctx: Any) -> Any:
            task_id = create_result.task_id
            log_debug(f"MCP tool '{ctx.tool_name}' is running as task {task_id}")
            drive = asyncio.ensure_future(
                super()._resolve_task(create_result, replace(ctx, read_timeout_seconds=task_timeout_seconds))
            )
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
                await asyncio.shield(_cancel_on_server(ctx.session, task_id))
                raise

    return AgnoTasksClientExtension(elicitation_callback)
