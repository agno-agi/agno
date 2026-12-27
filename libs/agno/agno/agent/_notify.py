"""Run the agent's `notify` once per run, as soon as the way it ended is stored.

A run can end on many paths, and one attempt can start a terminal write that fails before another
attempt succeeds. So a terminal write records the end first and tells it only once it has landed:
before the terminal event reaches a stream's consumer, who may resume or drop the run on seeing it.
The run function's outermost `finally` covers what is left, such as a failure that could not be stored.
"""

from __future__ import annotations

import asyncio
from copy import copy
from inspect import isawaitable, iscoroutine
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, Iterator, List, Optional, Tuple, Union

from agno.notifiers.base import DEFAULT_NOTIFY_ON, Notifier, _outcomes
from agno.run import RunContext
from agno.run.agent import RunOutput
from agno.run.background import _background_tasks
from agno.run.base import RunStatus
from agno.run.concurrency import is_worker_managed
from agno.session import AgentSession
from agno.utils.hooks import filter_hook_args, get_hook_name
from agno.utils.log import log_exception, log_warning

if TYPE_CHECKING:
    from agno.agent.agent import Agent

AnyNotifier = Union[Notifier, Callable[..., Any]]

# How long an async run waits for its notification. A slower one still goes out, without holding up the run.
NOTIFY_WAIT_SECONDS = 10.0

_RUN_ENDS_ATTR = "_run_ends"


class _RunEnd:
    """How far one run has got with telling its end."""

    def __init__(self) -> None:
        self.run_output: Optional[RunOutput] = None
        self.told = False
        self.finished = False
        self.task: Optional[asyncio.Task[None]] = None
        self.interrupt: Optional[KeyboardInterrupt] = None

    def __deepcopy__(self, memo: Dict[int, Any]) -> _RunEnd:
        # Background hooks deep-copy the run context, and a task cannot be copied
        return self


def _run_end(run_context: Optional[RunContext], run_id: Optional[str]) -> Optional[_RunEnd]:
    if run_context is None:
        return None
    return run_context.__dict__.get(_RUN_ENDS_ATTR, {}).get(run_id)


def record_run_end(agent: Agent, run_response: RunOutput, run_context: Optional[RunContext]) -> None:
    """Record that this run is ending. Call before the terminal write."""
    if not agent.notify or run_context is None:
        return
    end = _run_end(run_context, run_response.run_id)
    if end is None or end.finished:
        # Keyed by run: agents running side by side may have been given the same context
        end = run_context.__dict__.setdefault(_RUN_ENDS_ATTR, {})[run_response.run_id] = _RunEnd()
    if end.told and run_response.status == RunStatus.cancelled:
        # The consumer dropped the stream at the event that said how the run ended
        return
    end.run_output = run_response
    end.told = False


def run_end_told(run_context: Optional[RunContext], run_response: RunOutput) -> bool:
    """Whether the run function in progress has already told how this run ended."""
    end = _run_end(run_context, run_response.run_id)
    return end is not None and end.told and not end.finished


def _notifiers(agent: Agent) -> List[AnyNotifier]:
    return list(agent.notify) if isinstance(agent.notify, (list, tuple)) else [agent.notify]  # type: ignore[list-item]


def _calls(
    agent: Agent,
    run_context: RunContext,
    run_output: RunOutput,
    session: Optional[AgentSession],
    user_id: Optional[str],
) -> Iterator[Tuple[AnyNotifier, Dict[str, Any]]]:
    args = {
        "run_output": run_output,
        "agent": agent,
        "session": session,
        "run_context": run_context,
        "user_id": user_id,
        "metadata": run_context.metadata,
    }
    for notifier in _notifiers(agent):
        yield notifier, args


def _wants(notifier: AnyNotifier, run_output: RunOutput) -> bool:
    outcomes = _outcomes(notifier.on) if isinstance(notifier, Notifier) else DEFAULT_NOTIFY_ON
    return run_output.status is not None and RunStatus(run_output.status).name in outcomes


def _name(notifier: AnyNotifier) -> str:
    return type(notifier).__name__ if isinstance(notifier, Notifier) else get_hook_name(notifier)


def _send(agent: Agent, run_context: RunContext, run_output: RunOutput, *scope: Any) -> None:
    for notifier, args in _calls(agent, run_context, run_output, *scope):
        try:
            if not _wants(notifier, run_output):
                continue
            if isinstance(notifier, Notifier):
                result: Any = notifier.notify(run_output, agent)  # type: ignore[func-returns-value]
            else:
                result = notifier(**filter_hook_args(notifier, args))
            if isawaitable(result):
                if iscoroutine(result):
                    result.close()
                log_warning(
                    f"Async notifier '{_name(notifier)}' cannot be used with sync run(). "
                    "Use arun() instead. Skipping notification."
                )
        except (Exception, asyncio.CancelledError):
            log_exception(f"Notifier '{_name(notifier)}' failed")


async def _asend(agent: Agent, run_context: RunContext, run_output: RunOutput, *scope: Any) -> None:
    for notifier, args in _calls(agent, run_context, run_output, *scope):
        try:
            if not _wants(notifier, run_output):
                continue
            if isinstance(notifier, Notifier):
                await notifier.anotify(run_output, agent)
            else:
                # In a thread, so a sync function does not block the loop. An async one only builds its coroutine there.
                result = await asyncio.to_thread(notifier, **filter_hook_args(notifier, args))
                if isawaitable(result):
                    await result
        except (Exception, asyncio.CancelledError):
            log_exception(f"Notifier '{_name(notifier)}' failed")


def _start(coroutine: Awaitable[None]) -> asyncio.Task[None]:
    task: asyncio.Task[None] = asyncio.ensure_future(coroutine)  # type: ignore[assignment]
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    return task


def tell_run_end(
    agent: Agent,
    run_context: Optional[RunContext],
    run_response: RunOutput,
    session: Optional[AgentSession],
    user_id: Optional[str] = None,
) -> None:
    """Notify of the recorded end. Call after the terminal write. A failing notifier does not stop the others."""
    end = _run_end(run_context, run_response.run_id)
    if run_context is None or end is None or end.finished or end.told or end.run_output is None:
        return
    end.told = True
    try:
        _send(agent, run_context, end.run_output, session, user_id)
    except KeyboardInterrupt as interrupt:
        # Raised once the run function is done: here it would mark the stored run as cancelled
        end.interrupt = interrupt


def atell_run_end(
    agent: Agent,
    run_context: Optional[RunContext],
    run_response: RunOutput,
    session: Optional[AgentSession],
    user_id: Optional[str] = None,
) -> None:
    """Async variant of :func:`tell_run_end`. It starts the notification, and `afinish_run_end` waits for it.

    Waiting here would let a client that disconnects meanwhile turn the stored run into a cancelled one.
    """
    end = _run_end(run_context, run_response.run_id)
    if run_context is None or end is None or end.finished or end.told or end.run_output is None:
        return
    end.told = True
    # A copy, because a consumer that resumes the run changes the same object
    end.task = _start(_asend(agent, run_context, copy(end.run_output), session, user_id))


def _record_untold_failure(
    agent: Agent,
    run_context: RunContext,
    run_response: Optional[RunOutput],
    session: Optional[AgentSession],
) -> Optional[_RunEnd]:
    """The end to finish. A success or pause that could not be stored did not happen, so it is dropped."""
    end = _run_end(run_context, run_response.run_id) if run_response is not None else None
    if run_response is None or (end is not None and end.finished):
        return None
    if end is None and session is None and run_response.status == RunStatus.error:
        # A run whose session could not be loaded fails without a terminal write
        record_run_end(agent, run_response, run_context)
        end = _run_end(run_context, run_response.run_id)
    if end is not None and not end.told and run_response.status not in (RunStatus.error, RunStatus.cancelled):
        end.run_output = None
    return end


def finish_run_end(
    agent: Agent,
    run_context: RunContext,
    run_response: Optional[RunOutput],
    session: Optional[AgentSession],
    user_id: Optional[str] = None,
) -> None:
    """Notify of a failure that was not stored. Call last in the run function's outermost `finally`."""
    if not agent.notify:
        return
    end = _record_untold_failure(agent, run_context, run_response, session)
    if run_response is None or end is None:
        return
    tell_run_end(agent, run_context, run_response, session, user_id)
    end.finished, end.run_output = True, None
    if end.interrupt is not None:
        raise end.interrupt


async def afinish_run_end(
    agent: Agent,
    run_context: RunContext,
    run_response: Optional[RunOutput],
    session: Optional[AgentSession],
    user_id: Optional[str] = None,
) -> None:
    """Async variant of :func:`finish_run_end`. Also waits for the notification, within limits."""
    if not agent.notify:
        return
    end = _record_untold_failure(agent, run_context, run_response, session)
    if run_response is None or end is None:
        return
    atell_run_end(agent, run_context, run_response, session, user_id)
    task, end.finished, end.run_output, end.task = end.task, True, None, None
    # A server's loop outlives the run, so nothing needs to wait there. For a queued run it would also
    # count toward the job's timeout, which fails a run that is already stored.
    if task is None or agent._run_hooks_in_background or is_worker_managed(run_response.run_id or ""):
        return
    # Not a plain await: neither the notifier's outcome nor cancelling this run may reach the other
    _, pending = await asyncio.wait({task}, timeout=NOTIFY_WAIT_SECONDS)
    if pending:
        log_warning(f"Run {run_response.run_id} ended, and its notification is still being sent")


def anotify_detached_end(
    agent: Agent,
    run_context: RunContext,
    run_response: RunOutput,
    session: Optional[AgentSession],
    user_id: Optional[str] = None,
) -> None:
    """Notify of an end that was stored by a detached write, after the run function returned."""
    if agent.notify:
        _start(_asend(agent, run_context, copy(run_response), session, user_id))


def anotify_background_failure(
    agent: Agent,
    run_context: RunContext,
    run_response: RunOutput,
    session: Optional[AgentSession],
    user_id: Optional[str] = None,
) -> None:
    """Notify of a background run that ended outside its run function, such as one that never got to start."""
    end = _run_end(run_context, run_response.run_id)
    if end is None or not end.told:
        anotify_detached_end(agent, run_context, run_response, session, user_id)
