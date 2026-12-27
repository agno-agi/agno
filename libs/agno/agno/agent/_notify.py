"""Run the agent's `notify` once per run, after the run has ended.

A run can end on many paths, and one attempt can start a terminal write that fails before another
attempt succeeds. So the terminal writes only record the run that ended, and the run function's
outermost `finally` sends the notification. A continue that is refused before it starts records
nothing: the stored run still reads paused or failed from earlier, and that was already notified.
"""

from __future__ import annotations

import asyncio
from inspect import isawaitable, iscoroutinefunction
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Optional, Union

from agno.notifiers.base import DEFAULT_NOTIFY_ON, Notifier
from agno.run import RunContext
from agno.run.agent import RunOutput
from agno.run.background import _background_tasks
from agno.run.base import RunStatus
from agno.session import AgentSession
from agno.utils.hooks import filter_hook_args, get_hook_name
from agno.utils.log import log_exception, log_warning

if TYPE_CHECKING:
    from agno.agent.agent import Agent

_ENDED_RUN_ATTR = "_ended_run"


def record_run_end(agent: Agent, run_response: RunOutput, run_context: Optional[RunContext]) -> None:
    """Record that this run ended. The latest record wins."""
    if agent.notify and run_context is not None:
        setattr(run_context, _ENDED_RUN_ATTR, run_response)


def _take_ended_run(
    run_context: RunContext, run_response: Optional[RunOutput], session: Optional[AgentSession]
) -> Optional[RunOutput]:
    ended = run_context.__dict__.pop(_ENDED_RUN_ATTR, None)
    if ended is not None:
        return ended
    # A run whose session could not be loaded fails without a terminal write
    if session is None and run_response is not None and run_response.status == RunStatus.error:
        return run_response
    return None


def _notifiers_for(agent: Agent, run_output: RunOutput) -> List[Union[Notifier, Callable[..., Any]]]:
    if run_output.status is None:
        return []
    outcome = RunStatus(run_output.status).name
    notifiers = list(agent.notify) if isinstance(agent.notify, (list, tuple)) else [agent.notify]
    return [n for n in notifiers if n and outcome in (n.on if isinstance(n, Notifier) else DEFAULT_NOTIFY_ON)]


def _function_args(
    agent: Agent,
    run_output: RunOutput,
    run_context: RunContext,
    session: Optional[AgentSession],
    user_id: Optional[str],
) -> Dict[str, Any]:
    return {
        "run_output": run_output,
        "agent": agent,
        "session": session,
        "run_context": run_context,
        "user_id": user_id,
        "metadata": run_context.metadata,
    }


def _name(notifier: Union[Notifier, Callable[..., Any]]) -> str:
    return type(notifier).__name__ if isinstance(notifier, Notifier) else get_hook_name(notifier)


def _is_async(function: Callable[..., Any]) -> bool:
    return iscoroutinefunction(function) or iscoroutinefunction(getattr(function, "__call__", None))


def notify_run_end(
    agent: Agent,
    run_context: RunContext,
    run_response: Optional[RunOutput],
    session: Optional[AgentSession],
    user_id: Optional[str] = None,
) -> None:
    """Notify if this run ended. A failing notifier is logged and does not stop the others."""
    if not agent.notify:
        return
    run_output = _take_ended_run(run_context, run_response, session)
    if run_output is None:
        return
    args = _function_args(agent, run_output, run_context, session, user_id)
    for notifier in _notifiers_for(agent, run_output):
        try:
            if isinstance(notifier, Notifier):
                notifier.notify(run_output, agent)
            elif _is_async(notifier):
                log_warning(
                    f"Async notify function '{_name(notifier)}' cannot be used with sync run(). "
                    "Use arun() instead. Skipping notification."
                )
            else:
                notifier(**filter_hook_args(notifier, args))
        except Exception:
            log_exception(f"Notifier '{_name(notifier)}' failed")


async def anotify_run_end(
    agent: Agent,
    run_context: RunContext,
    run_response: Optional[RunOutput],
    session: Optional[AgentSession],
    user_id: Optional[str] = None,
) -> None:
    """Async variant of :func:`notify_run_end`. Sync functions run in a thread."""
    if not agent.notify:
        return
    run_output = _take_ended_run(run_context, run_response, session)
    if run_output is None:
        return
    notifiers = _notifiers_for(agent, run_output)
    if not notifiers:
        return
    args = _function_args(agent, run_output, run_context, session, user_id)

    async def send() -> None:
        for notifier in notifiers:
            try:
                if isinstance(notifier, Notifier):
                    await notifier.anotify(run_output, agent)
                elif _is_async(notifier):
                    await notifier(**filter_hook_args(notifier, args))
                else:
                    result = await asyncio.to_thread(notifier, **filter_hook_args(notifier, args))
                    if isawaitable(result):
                        await result
            except Exception:
                log_exception(f"Notifier '{_name(notifier)}' failed")

    # A client disconnect cancels this await. The task is detached, so the notification still goes out.
    task = asyncio.create_task(send())
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    await asyncio.shield(task)
