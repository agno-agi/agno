"""Recover a Claude workspace note on a second computer on AgentCore.

AgentCore compute and Claude on Bedrock are billable.
See README.md for setup, storage and expected output.
"""

import os
from pathlib import Path
from uuid import uuid4

from agno.agents.claude import ClaudeAgent
from agno.db.postgres import PostgresDb
from agno.run.base import RunStatus
from agno.sandbox.agentcore import AgentCoreSandbox
from agno.sandbox.checkpoint import FileCheckpointStore
from agno.sandbox.coordinator import SandboxCoordinator

if __name__ == "__main__":
    runtime_arn = os.getenv("AGENTCORE_RUNTIME_ARN")
    if not runtime_arn or len(runtime_arn.split(":")) < 6:
        raise SystemExit("Set AGENTCORE_RUNTIME_ARN to your deployed runtime ARN.")

    db = PostgresDb(
        db_url=os.getenv(
            "AGNO_SANDBOX_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"
        )
    )
    checkpoints = FileCheckpointStore(Path.home() / ".agno" / "sandbox" / "checkpoints")
    sandbox = AgentCoreSandbox(
        runtime_arn,
        env={
            "CLAUDE_CODE_USE_BEDROCK": "1",
            "AWS_REGION": runtime_arn.split(":")[3],
        },
        checkpoints=checkpoints,
    )
    coordinator = SandboxCoordinator(
        db, sandbox, sandbox.checkpoint_transfer(checkpoints)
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
        db=db,
        sandbox=sandbox,
    )
    session_id = "sandbox-claude-agentcore-" + uuid4().hex[:8]

    try:
        first = agent.run(
            "Write release.txt with one line: 'Bluebird ships Friday'. Reply with its filename.",
            session_id=session_id,
        )
        if first.status != RunStatus.completed:
            raise SystemExit(f"First turn ended with {first.status.value}.")
        print("Turn 1:", first.content)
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
