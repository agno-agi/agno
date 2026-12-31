"""Serve a queued Claude agent with Read and Write on AgentCore.

AgentCore compute and Claude on Bedrock are billable.
See README.md for setup, storage and expected output.
"""

import os
from pathlib import Path

from agno.agents.claude import ClaudeAgent
from agno.db.postgres import PostgresDb
from agno.job_queue.config import QueueConfig, RedisCoordination
from agno.os import AgentOS
from agno.sandbox.agentcore import AgentCoreSandbox
from agno.sandbox.checkpoint import FileCheckpointStore
from agno.sandbox.s3 import S3CheckpointStore


def create_agent_os() -> AgentOS:
    runtime_arn = os.getenv("AGENTCORE_RUNTIME_ARN")
    if not runtime_arn or len(runtime_arn.split(":")) < 6:
        raise SystemExit("Set AGENTCORE_RUNTIME_ARN to your deployed runtime ARN.")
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
        model=os.getenv("AGNO_SANDBOX_MODEL", "us.anthropic.claude-sonnet-5"),
        permission_mode="dontAsk",
        tools=["Read", "Write"],
        allowed_tools=["Read", "Write"],
        strict_mcp_config=True,
        setting_sources=[],
        max_turns=6,
        sandbox=AgentCoreSandbox(
            runtime_arn,
            env={
                "CLAUDE_CODE_USE_BEDROCK": "1",
                "AWS_REGION": runtime_arn.split(":")[3],
            },
            checkpoints=checkpoints,
        ),
    )
    # Optional: adds live streams and resume from any replica.
    redis_url = os.getenv("AGNO_SANDBOX_REDIS_URL")
    return AgentOS(
        id="sandbox-claude-agentcore",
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
