"""Track cancellation in a temporary JSON file before the model starts."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from agno.agent import Agent
from agno.exceptions import RunCancelledException
from agno.run.agent import RunCancelledEvent, RunErrorEvent, RunStartedEvent
from agno.run.cancel import get_cancellation_manager, set_cancellation_manager
from agno.run.cancellation_management.base import BaseRunCancellationManager


class FileBasedCancellationManager(BaseRunCancellationManager):
    """Share a single manager within one process. Each operation locks the file state."""

    def __init__(self, path: Path):
        self.path = path
        self.lock = Lock()
        if not self.path.exists():
            self.path.write_text("{}")

    def _read(self) -> dict[str, bool]:
        return json.loads(self.path.read_text())

    def register_run(self, run_id: str) -> None:
        with self.lock:
            state = self._read()
            # Preserve a cancellation that arrived before registration.
            state.setdefault(run_id, False)
            self.path.write_text(json.dumps(state))

    def cancel_run(self, run_id: str) -> bool:
        with self.lock:
            state = self._read()
            registered = run_id in state
            state[run_id] = True
            self.path.write_text(json.dumps(state))
            return registered

    def get_active_runs(self) -> dict[str, bool]:
        with self.lock:
            return self._read()

    def is_cancelled(self, run_id: str) -> bool:
        return self.get_active_runs().get(run_id, False)

    def raise_if_cancelled(self, run_id: str) -> None:
        if self.is_cancelled(run_id):
            raise RunCancelledException(f"Run {run_id} was cancelled")

    def cleanup_run(self, run_id: str) -> None:
        with self.lock:
            state = self._read()
            state.pop(run_id, None)
            self.path.write_text(json.dumps(state))

    async def aregister_run(self, run_id: str) -> None:
        self.register_run(run_id)

    async def acancel_run(self, run_id: str) -> bool:
        return self.cancel_run(run_id)

    async def aget_active_runs(self) -> dict[str, bool]:
        return self.get_active_runs()

    async def ais_cancelled(self, run_id: str) -> bool:
        return self.is_cancelled(run_id)

    async def araise_if_cancelled(self, run_id: str) -> None:
        self.raise_if_cancelled(run_id)

    async def acleanup_run(self, run_id: str) -> None:
        self.cleanup_run(run_id)


if __name__ == "__main__":
    agent = Agent(model="openai:gpt-6.1-terra")
    previous = get_cancellation_manager()
    with TemporaryDirectory() as folder:
        manager = FileBasedCancellationManager(Path(folder) / "runs.json")
        set_cancellation_manager(manager)
        try:
            for event in agent.run("Tell a story.", stream=True, stream_events=True):
                if isinstance(event, RunStartedEvent) and event.run_id:
                    print("Registered:", manager.get_active_runs())
                    agent.cancel_run(event.run_id)
                    print("Requested:", manager.get_active_runs())
                elif isinstance(event, RunCancelledEvent):
                    print("Cancelled:", event.run_id)
                elif isinstance(event, RunErrorEvent):
                    raise RuntimeError(event.content)
            print("After cleanup:", manager.get_active_runs())
        finally:
            set_cancellation_manager(previous)
