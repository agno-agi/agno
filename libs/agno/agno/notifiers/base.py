"""Base class for notifiers: tell someone how an agent run ended."""

import asyncio
from abc import ABC, abstractmethod
from inspect import isawaitable
from typing import TYPE_CHECKING, Any, FrozenSet, Iterable, Literal, Optional, Union, get_args

from agno.run.agent import RunOutput

if TYPE_CHECKING:
    from agno.agent.agent import Agent

NotifyOn = Literal["completed", "error", "paused", "cancelled"]

# Cancelling is usually something the person did themselves, so it is opt-in.
DEFAULT_NOTIFY_ON: FrozenSet[str] = frozenset({"completed", "error", "paused"})


def _outcomes(on: Any) -> FrozenSet[str]:
    if on is None:
        return DEFAULT_NOTIFY_ON
    return frozenset([on] if isinstance(on, str) else on)


class Notifier(ABC):
    """Sends a notification when a run ends.

    Subclasses implement `notify`. Override `anotify` as well when the service has an async client.
    An exception raised by either is logged and never changes the run.

    Args:
        on: The outcomes to notify for. Defaults to completed, error and paused. A run that times out
            or whose client disconnects ends as cancelled.
    """

    # Set on the class too, so a subclass whose __init__ does not call super() still works
    on: Optional[Union[NotifyOn, Iterable[NotifyOn]]] = None

    def __init__(self, on: Optional[Union[NotifyOn, Iterable[NotifyOn]]] = None):
        outcomes = _outcomes(self.on if on is None else on)
        unknown = outcomes - set(get_args(NotifyOn))
        if unknown:
            raise ValueError(f"Unknown outcomes in `on`: {sorted(unknown)}. Use any of {list(get_args(NotifyOn))}")
        self.on = outcomes  # type: ignore[assignment]

    @abstractmethod
    def notify(self, run_output: RunOutput, agent: "Agent") -> Any:
        """Send the notification. `run_output.status` says how the run ended. The return value is not used."""

    async def anotify(self, run_output: RunOutput, agent: "Agent") -> None:
        """Async variant of `notify`. Runs it in a thread by default, so the event loop is not blocked."""
        result = await asyncio.to_thread(self.notify, run_output, agent)
        if isawaitable(result):
            await result
