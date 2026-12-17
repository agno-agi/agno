import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from time import time
from typing import Collection, Iterable, List
from uuid import uuid4


@dataclass
class RunSteer:
    """A message sent to a run while it executes.

    The run takes it in after its current tool batch, or once the model has answered
    when no tool is running, as a user message whose ``id`` is the steer's ``id``. With
    ``interrupt`` the run does not wait for that point: it stops the model call or the
    tool batch it is in and takes the steer in.
    """

    content: str
    id: str = field(default_factory=lambda: str(uuid4()))
    created_at: float = field(default_factory=time)
    interrupt: bool = False


class BaseRunSteeringManager(ABC):
    """Holds the steers sent to runs until each run takes them in.

    A steer is read first and acknowledged later, once the run has stored it, so a
    run that stops in between, or whose write failed, finds it again when it is resumed.
    Steers are returned in the order they were added. A run that ends for good drops the
    steers it never took in. Use set_steering_manager() to replace the global instance
    with your own.
    """

    # Whether a steer held here can be read by a run executing in another process.
    reaches_other_processes: bool = True
    # How often await_interrupt() looks for an interrupting steer, in a manager that cannot be notified.
    interrupt_poll_seconds: float = 0.5

    @abstractmethod
    def add_steer(self, run_id: str, steer: RunSteer) -> None:
        """Hold a steer for a run. Raises when it cannot be held.

        A steer added under the id of one that is still held replaces it, where that one stood.
        """
        pass

    @abstractmethod
    async def aadd_steer(self, run_id: str, steer: RunSteer) -> None:
        """Hold a steer for a run (async version). Raises when it cannot be held."""
        pass

    @abstractmethod
    def get_pending_steers(self, run_id: str) -> List[RunSteer]:
        """The steers a run has not acknowledged, oldest first."""
        pass

    @abstractmethod
    async def aget_pending_steers(self, run_id: str) -> List[RunSteer]:
        """The steers a run has not acknowledged, oldest first (async version)."""
        pass

    @abstractmethod
    def ack_steers(self, run_id: str, steer_ids: Iterable[str]) -> None:
        """Drop the steers a run has stored."""
        pass

    @abstractmethod
    async def aack_steers(self, run_id: str, steer_ids: Iterable[str]) -> None:
        """Drop the steers a run has stored (async version)."""
        pass

    def withdraw_steers(self, run_id: str, steer_ids: Iterable[str]) -> None:
        """Drop steers a run must not take in any more. Raises when they could not be dropped.

        ack_steers() is called from inside a run, which must not fail on it, so a manager may let it
        fail without raising. The caller here decides from the answer whether the messages of these
        steers run elsewhere, and must not take a failure for a withdrawal. A manager whose
        ack_steers() can fail without raising overrides this.
        """
        self.ack_steers(run_id, steer_ids)

    async def awithdraw_steers(self, run_id: str, steer_ids: Iterable[str]) -> None:
        """Drop steers a run must not take in any more (async version). Raises when they could not be dropped."""
        await self.aack_steers(run_id, steer_ids)

    @abstractmethod
    def drop_steers(self, run_id: str) -> int:
        """Drop every steer held for a run, which ended without taking them in. Returns how many."""
        pass

    @abstractmethod
    async def adrop_steers(self, run_id: str) -> int:
        """Drop every steer held for a run (async version). Returns how many."""
        pass

    async def await_interrupt(self, run_id: str, seen: Collection[str] = ()) -> List[str]:
        """Wait until a run has pending steers that ask it to stop now, and return their ids.

        ``seen`` holds the ids the run already acted on. This default looks every
        ``interrupt_poll_seconds``; a manager that is told when a steer arrives overrides it.
        """
        while True:
            ids = [
                steer.id for steer in await self.aget_pending_steers(run_id) if steer.interrupt and steer.id not in seen
            ]
            if ids:
                return ids
            await asyncio.sleep(self.interrupt_poll_seconds)
