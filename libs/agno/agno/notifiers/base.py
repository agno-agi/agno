"""Base class for notifiers: tell someone how an agent run ended."""

import asyncio
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, FrozenSet, Literal, Optional, Sequence, get_args

from agno.run.agent import RunOutput

if TYPE_CHECKING:
    from agno.agent.agent import Agent

NotifyOn = Literal["completed", "error", "paused", "cancelled"]

# Cancelling is something the person did themselves, so it is opt-in.
DEFAULT_NOTIFY_ON: FrozenSet[str] = frozenset({"completed", "error", "paused"})


class Notifier(ABC):
    """Sends a notification when a run ends.

    Subclasses implement `notify`. Override `anotify` as well when the service has an async client.
    An exception raised by either is logged and never changes the run.

    Args:
        on: The outcomes to notify for. Defaults to completed, error and paused.
    """

    # Set on the class too, so a subclass whose __init__ does not call super() still works
    on: FrozenSet[str] = DEFAULT_NOTIFY_ON

    def __init__(self, on: Optional[Sequence[NotifyOn]] = None):
        if on is not None:
            self.on = frozenset([on] if isinstance(on, str) else on)
        unknown = self.on - set(get_args(NotifyOn))
        if unknown:
            raise ValueError(f"Unknown outcomes in `on`: {sorted(unknown)}. Use any of {list(get_args(NotifyOn))}")

    @abstractmethod
    def notify(self, run_output: RunOutput, agent: "Agent") -> None:
        """Send the notification. `run_output.status` says how the run ended."""

    async def anotify(self, run_output: RunOutput, agent: "Agent") -> None:
        """Async variant of `notify`. Runs it in a thread by default, so the event loop is not blocked."""
        await asyncio.to_thread(self.notify, run_output, agent)
