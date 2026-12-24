"""Compare the first S3 checkpoint read with later reads from a local cache.

Use a dedicated bucket and PostgreSQL. This example keeps the checkpoint
and removes only the temporary local cache and its own warm computer.
See README.md for setup. AWS requests and storage can incur charges.
"""

import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from agno.db.postgres import PostgresDb
from agno.run.base import RunStatus
from agno.sandbox.checkpoint import (
    CheckpointArchive,
    CheckpointRef,
)
from agno.sandbox.coordinator import SandboxCoordinator
from agno.sandbox.docker import DockerSandbox
from agno.sandbox.fixture import FixtureAgent
from agno.sandbox.s3 import S3CheckpointStore

if __name__ == "__main__":
    bucket = os.getenv("AGNO_SANDBOX_CHECKPOINT_BUCKET")
    if not bucket:
        raise SystemExit(
            "Set AGNO_SANDBOX_CHECKPOINT_BUCKET to a dedicated test bucket."
        )

    # Keep each run's objects separate from any other checkpoints.
    prefix = f"cookbook/{uuid4().hex}/"

    db = PostgresDb(
        db_url=os.getenv(
            "AGNO_SANDBOX_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"
        )
    )
    session_id = "checkpoint-cache-" + uuid4().hex[:8]

    with TemporaryDirectory() as directory:
        root = Path(directory)
        store = S3CheckpointStore(
            bucket,
            prefix=prefix,
            cache_dir=root / "cache",
            cache_bytes=256 * 1024 * 1024,
        )
        # boto3 reports every request it sends; count the object downloads.
        downloads = []
        store.client.meta.events.register(
            "request-created.s3.GetObject", lambda **kwargs: downloads.append(1)
        )

        sandbox = DockerSandbox(
            os.getenv("AGNO_SANDBOX_IMAGE", "agno-sandbox:local"),
            namespace="checkpoint-cache",
            memory_mb=512,
            env={"AGNO_SANDBOX_TEST_RUNTIME": "1"},
            checkpoints=store,
        )
        agent = FixtureAgent(id="engineer", db=db, sandbox=sandbox)

        coordinator = SandboxCoordinator(
            db, sandbox, sandbox.checkpoint_transfer(store)
        )
        try:
            run = agent.run("Write the first draft", session_id=session_id)
            if run.status != RunStatus.completed or not run.metadata:
                raise SystemExit(
                    f"Could not checkpoint the turn. Status: {run.status.value}"
                )
            reference = CheckpointRef(**run.metadata["sandbox"]["checkpoint"])
            print("Checkpoint:", store.key(reference), reference.size, "bytes")

            # Compare requests made by each open. Retries can also appear in the count.
            for attempt in range(1, 6):
                before = len(downloads)
                started = time.monotonic()
                with store.open_archive(reference) as archive:
                    state = CheckpointArchive().restore(
                        archive, root / f"restore-{attempt}"
                    )
                elapsed = time.monotonic() - started
                print(
                    f"Open {attempt}: {elapsed * 1000:.0f} ms, GETs: {len(downloads) - before}"
                )
            print(
                "Run in archive:", state["binding"]["run_id"], "Expected:", run.run_id
            )

            # Another process on the same host can use the same cache.
            other = S3CheckpointStore(bucket, prefix=prefix, cache_dir=root / "cache")
            other.client.meta.events.register(
                "request-created.s3.GetObject", lambda **kwargs: downloads.append(1)
            )
            before = len(downloads)
            with other.open_archive(reference) as archive:
                print("Reopened bytes:", archive.stat().st_size)
            print("GETs with the second store:", len(downloads) - before)
        finally:
            coordinator.retire_computer(session_id, agent_id=agent.get_id())
