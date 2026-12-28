"""Reconnect a second coordinator after the first caller stops waiting.

The fixture appends its run ID to a file in Docker. The final count shows
how many times the work ran. Use PostgreSQL and the image from README.md.
"""

import asyncio
import os
import time
from contextlib import suppress
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from agno.db.postgres import PostgresDb
from agno.run.base import RunStatus
from agno.sandbox.checkpoint import CheckpointRef, FileCheckpointStore
from agno.sandbox.coordinator import SandboxCoordinator
from agno.sandbox.docker import DockerCheckpointTransfer, DockerSandbox


async def main() -> None:
    db = PostgresDb(
        db_url=os.getenv(
            "AGNO_SANDBOX_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"
        )
    )
    sandbox = DockerSandbox(
        os.getenv("AGNO_SANDBOX_IMAGE", "agno-sandbox:local"),
        namespace="resume-after-disconnect",
        memory_mb=512,
    )
    session_id = "resume-" + uuid4().hex[:8]
    turn: dict = dict(
        agent_id="coder",
        sdk="fixture",
        env={"AGNO_SANDBOX_TEST_RUNTIME": "1"},
        run_id=session_id + "-1",
        input="Refactor the module",
        config={"delay": 10, "steps": 10},
    )

    with TemporaryDirectory() as directory:
        root = Path(directory)
        checkpoints = FileCheckpointStore(
            Path.home() / ".agno" / "sandbox" / "checkpoints"
        )
        transfer = DockerCheckpointTransfer(sandbox, checkpoints)
        first = SandboxCoordinator(db, sandbox, transfer)
        second = SandboxCoordinator(db, sandbox, transfer)
        try:
            caller = asyncio.create_task(first.arun(session_id, **turn))
            await asyncio.sleep(5)
            if caller.cancel():
                print("First caller stopped waiting after five seconds.")
            else:
                print("The original turn already finished. Reopening its result.")
            with suppress(asyncio.CancelledError):
                await caller

            started = time.monotonic()
            result = await second.arun(session_id, **turn)
            print(
                f"Second caller received {result.status.value} after {time.monotonic() - started:.1f}s."
            )
            if (
                result.status != RunStatus.completed
                or not result.metadata
                or not result.run_id
            ):
                raise SystemExit("No completed checkpoint to inspect.")
            reference = CheckpointRef(**result.metadata["sandbox"]["checkpoint"])
            checkpoints.restore(reference, root / "opened")
            effects = (
                (root / "opened/workspace/fixture-effects.txt").read_text().split()
            )
            print("Run ID:", result.run_id)
            print("Occurrences in the committed file:", effects.count(result.run_id))
        finally:
            await second.aretire_computer(session_id, agent_id=turn["agent_id"])


if __name__ == "__main__":
    asyncio.run(main())
