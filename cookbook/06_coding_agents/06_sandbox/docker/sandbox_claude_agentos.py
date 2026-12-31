"""Serve a queued Claude agent with Read and Write in Docker.

Claude calls can incur charges.
See README.md for setup, storage and expected output.
"""

import os
from pathlib import Path

from agno.agents.claude import ClaudeAgent
from agno.db.postgres import PostgresDb
from agno.job_queue.config import QueueConfig, RedisCoordination
from agno.os import AgentOS
from agno.sandbox.checkpoint import FileCheckpointStore
from agno.sandbox.docker import DockerSandbox
from agno.sandbox.s3 import S3CheckpointStore


def create_agent_os() -> AgentOS:
    if not (os.getenv("ANTHROPIC_API_KEY") or os.getenv("CLAUDE_CODE_OAUTH_TOKEN")):
        raise SystemExit(
            "Set ANTHROPIC_API_KEY or CLAUDE_CODE_OAUTH_TOKEN for the Docker runtime."
        )
    # Every replica must restore every other replica's checkpoints. With AGNO_SANDBOX_CHECKPOINT_BUCKET
    # set they live in that S3 bucket, which any number of replicas share. Without it they stay in a
    # directory on this host, which is only safe while this one process is the deployment's only replica.
    bucket = os.getenv("AGNO_SANDBOX_CHECKPOINT_BUCKET")
    checkpoints = (
        S3CheckpointStore(bucket, prefix="sandbox/checkpoints")
        if bucket
        else FileCheckpointStore(Path.home() / ".agno" / "sandbox" / "checkpoints")
    )

    db = PostgresDb(
        db_url=os.getenv(
            "AGNO_SANDBOX_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"
        )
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
        sandbox=DockerSandbox(
            os.getenv("AGNO_SANDBOX_IMAGE", "agno-sandbox:local"),
            network="isolated",
            # A host whose networks overlap the default range sets AGNO_SANDBOX_SUBNET to a free one.
            subnet=os.environ.get("AGNO_SANDBOX_SUBNET", "172.30.0.0/22"),
            memory_mb=1024,
            checkpoints=checkpoints,
        ),
    )
    # Optional: adds live streams and resume from any replica.
    redis_url = os.getenv("AGNO_SANDBOX_REDIS_URL")
    return AgentOS(
        id="sandbox-claude",
        agents=[agent],
        db=db,
        queue=QueueConfig(
            durable=True,
            db=db,
            redis=RedisCoordination(url=redis_url) if redis_url else None,
        ),
        telemetry=False,
    )


if __name__ == "__main__":
    agent_os = create_agent_os()
    agent_os.serve(
        app=agent_os.get_app(),
        host="127.0.0.1",
        port=int(os.getenv("AGNO_SANDBOX_PORT", "7777")),
        reload=False,
    )
