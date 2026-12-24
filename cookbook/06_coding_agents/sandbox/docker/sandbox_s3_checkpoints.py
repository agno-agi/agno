"""Recover a Claude workspace note on a second computer in Docker.

Claude calls can incur charges. The S3 bucket retains checkpoint data.
See README.md for setup, storage and expected output.
"""

import os
from uuid import uuid4

from agno.agents.claude import ClaudeAgent
from agno.db.postgres import PostgresDb
from agno.run.base import RunStatus
from agno.sandbox.coordinator import SandboxCoordinator
from agno.sandbox.docker import DockerSandbox
from agno.sandbox.s3 import S3CheckpointStore

if __name__ == "__main__":
    if not (os.getenv("ANTHROPIC_API_KEY") or os.getenv("CLAUDE_CODE_OAUTH_TOKEN")):
        raise SystemExit(
            "Set ANTHROPIC_API_KEY or CLAUDE_CODE_OAUTH_TOKEN for the Docker runtime."
        )
    bucket = os.getenv("AGNO_SANDBOX_CHECKPOINT_BUCKET")
    if not bucket:
        raise SystemExit(
            "Set AGNO_SANDBOX_CHECKPOINT_BUCKET to a dedicated test bucket."
        )

    # Keep each run's objects separate from any other checkpoints.
    prefix = f"cookbook/{uuid4().hex}/"
    checkpoints = S3CheckpointStore(bucket, prefix=prefix)

    db = PostgresDb(
        db_url=os.getenv(
            "AGNO_SANDBOX_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"
        )
    )
    sandbox = DockerSandbox(
        os.getenv("AGNO_SANDBOX_IMAGE", "agno-sandbox:local"),
        network="isolated",
        # A host whose networks overlap the default range sets AGNO_SANDBOX_SUBNET to a free one.
        subnet=os.environ.get("AGNO_SANDBOX_SUBNET", "172.30.0.0/22"),
        memory_mb=1024,
        checkpoints=checkpoints,
    )
    coordinator = SandboxCoordinator(
        db, sandbox, sandbox.checkpoint_transfer(checkpoints)
    )
    agent = ClaudeAgent(
        id="coder",
        model="claude-sonnet-5-5",
        permission_mode="dontAsk",
        tools=["Read", "Write"],
        allowed_tools=["Read", "Write"],
        strict_mcp_config=True,
        setting_sources=[],
        max_turns=6,
        db=db,
        sandbox=sandbox,
    )
    session_id = "sandbox-s3-" + uuid4().hex[:8]

    try:
        first = agent.run(
            "Write release.txt with one line: 'Bluebird ships Friday'. Reply with its filename.",
            session_id=session_id,
        )
        if first.status != RunStatus.completed:
            raise SystemExit(f"First turn ended with {first.status.value}.")
        print("Turn 1:", first.content)
        listing = checkpoints.client.list_objects_v2(
            Bucket=bucket, Prefix=checkpoints.prefix
        )
        for item in listing.get("Contents", []):
            print("Checkpoint object:", item["Key"], item["Size"], "bytes")
        # Retire only this session's warm computer. The next turn restores its checkpoint.
        coordinator.retire_computer(session_id, agent_id=agent.get_id())
        second = agent.run(
            "Read the file you created. What ships, and when?",
            session_id=session_id,
        )
        if second.status != RunStatus.completed:
            raise SystemExit(f"Second turn ended with {second.status.value}.")
        print("Turn 2:", second.content)
        print(
            "Resumed a warm computer:",
            (second.metadata or {}).get("sandbox", {}).get("resumed"),
        )
    finally:
        coordinator.retire_computer(session_id, agent_id=agent.get_id())
