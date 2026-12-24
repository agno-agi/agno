"""Open a restored draft after retiring the computer that wrote it.

PostgreSQL stores both the session and the checkpoint bytes. Use a dedicated
database and the Docker image from README.md. No model credentials are needed.
"""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from agno.db.postgres import PostgresDb
from agno.run.base import RunStatus
from agno.sandbox.checkpoint import CheckpointArchive, CheckpointRef
from agno.sandbox.coordinator import SandboxCoordinator
from agno.sandbox.docker import DockerSandbox
from agno.sandbox.fixture import FixtureAgent
from agno.sandbox.postgres_checkpoints import PostgresCheckpointStore
from sqlalchemy import func, select

if __name__ == "__main__":
    db = PostgresDb(
        db_url=os.getenv(
            "AGNO_SANDBOX_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"
        )
    )
    # The agent's own database. Pass a separate PostgresDb to keep checkpoint bytes out of it.
    checkpoints = PostgresCheckpointStore(db)

    sandbox = DockerSandbox(
        os.getenv("AGNO_SANDBOX_IMAGE", "agno-sandbox:local"),
        namespace="postgres-checkpoints",
        memory_mb=512,
        env={"AGNO_SANDBOX_TEST_RUNTIME": "1"},
        checkpoints=checkpoints,
    )
    agent = FixtureAgent(id="engineer", db=db, sandbox=sandbox)
    session_id = "postgres-checkpoints-" + uuid4().hex[:8]

    coordinator = SandboxCoordinator(
        db, sandbox, sandbox.checkpoint_transfer(checkpoints)
    )
    try:
        first = agent.run("Write the first draft", session_id=session_id)
        if first.status != RunStatus.completed or not first.metadata:
            raise SystemExit(f"Draft failed with status {first.status.value}.")
        reference = CheckpointRef(**first.metadata["sandbox"]["checkpoint"])
        with db.db_engine.connect() as connection:
            chunks = connection.execute(
                select(func.count()).where(
                    checkpoints.chunks.c.sha256 == reference.sha256
                )
            ).scalar()
        print(
            f"Checkpoint {reference.sha256[:12]}: {reference.size} bytes in {chunks} rows"
        )

        coordinator.retire_computer(session_id, agent_id=agent.get_id())
        second = agent.run("Revise the draft", session_id=session_id)
        if (
            second.status != RunStatus.completed
            or not second.metadata
            or not second.run_id
        ):
            raise SystemExit(f"Revision failed with status {second.status.value}.")
        print("Resumed a warm computer:", second.metadata["sandbox"]["resumed"])
        with TemporaryDirectory() as directory:
            opened = Path(directory) / "restored"
            with agent.open_run_checkpoint(second.run_id) as archive:
                CheckpointArchive().restore(archive, opened)
            effects = (opened / "workspace" / "fixture-effects.txt").read_text().split()
            print("Run IDs in order:", first.run_id, second.run_id)
            print("Recorded in the restored file:", effects)
    finally:
        coordinator.retire_computer(session_id, agent_id=agent.get_id())
