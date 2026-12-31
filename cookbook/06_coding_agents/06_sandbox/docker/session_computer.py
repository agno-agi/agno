"""Inspect the workspace after a warm turn, a retry and a cold restore.

A fixture writes one run ID per execution. Compare the IDs and computer
generations in the output. See README.md for PostgreSQL and Docker setup.
"""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from agno.db.postgres import PostgresDb
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.sandbox.checkpoint import CheckpointRef, FileCheckpointStore
from agno.sandbox.coordinator import SandboxCoordinator
from agno.sandbox.docker import DockerCheckpointTransfer, DockerSandbox
from agno.session import AgentSession

if __name__ == "__main__":
    db = PostgresDb(
        db_url=os.getenv(
            "AGNO_SANDBOX_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"
        )
    )
    sandbox = DockerSandbox(
        os.getenv("AGNO_SANDBOX_IMAGE", "agno-sandbox:local"),
        namespace="session-computer",
        memory_mb=512,
    )
    session_id = "session-computer-" + uuid4().hex[:8]
    checkpoints = FileCheckpointStore(Path.home() / ".agno" / "sandbox" / "checkpoints")
    coordinator = SandboxCoordinator(
        db, sandbox, DockerCheckpointTransfer(sandbox, checkpoints)
    )

    def show_turn(number: int, prompt: str) -> None:
        run_id = f"{session_id}-{number}"
        result = coordinator.run(
            session_id,
            run_id=run_id,
            agent_id="coder",
            sdk="fixture",
            env={"AGNO_SANDBOX_TEST_RUNTIME": "1"},
            input=prompt,
        )
        if result.status != RunStatus.completed:
            raise SystemExit(f"Turn {number} ended with {result.status.value}.")
        run = db.get_run(run_id)
        session = db.get_session(session_id)
        if (
            not isinstance(run, RunOutput)
            or not run.metadata
            or not isinstance(session, AgentSession)
            or not session.session_data
        ):
            raise SystemExit("The stored run or session could not be opened.")
        details = run.metadata["sandbox"]
        checkpoint = CheckpointRef(**details["checkpoint"])
        print("Generation:", details["generation"], "Resumed:", details["resumed"])
        print("Run checkpoint:", checkpoint.sha256[:12])
        print(
            "Session checkpoint:",
            session.session_data["sandbox"]["checkpoint"]["sha256"][:12],
        )
        with TemporaryDirectory() as directory:
            opened = Path(directory) / "opened"
            checkpoints.restore(checkpoint, opened)
            print(
                "Saved turns:",
                (opened / "workspace/fixture-effects.txt").read_text().split(),
            )

    try:
        print("Start a draft, then revise it on the same computer.")
        show_turn(1, "Write the first draft")
        show_turn(2, "Revise the draft")
        print("Retry the revision using the same run ID.")
        show_turn(2, "Revise the draft")
        print("Retire the computer before the next turn.")
        coordinator.retire_computer(session_id, agent_id="coder")
        show_turn(3, "Publish a preview")
    finally:
        coordinator.retire_computer(session_id, agent_id="coder")
