"""Queue a team request with a sandboxed Claude engineer.

This example requires the Docker runtime image and PostgreSQL.
See README.md for setup and persistent storage.
"""

import os
from pathlib import Path

from agno.agents.claude import ClaudeAgent
from agno.db.postgres import PostgresDb
from agno.job_queue.config import QueueConfig
from agno.os import AgentOS
from agno.sandbox.checkpoint import FileCheckpointStore
from agno.sandbox.docker import DockerSandbox
from agno.team import Team


def create_agent_os() -> AgentOS:
    db = PostgresDb(
        db_url=os.getenv(
            "AGNO_SANDBOX_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"
        )
    )

    engineer = ClaudeAgent(
        id="sandboxed-engineer",
        name="Sandboxed Engineer",
        role="Saves and reads handoff notes in its own Docker workspace",
        model="claude-sonnet-5-5",
        tools=["Read", "Write"],
        allowed_tools=["Read", "Write"],
        permission_mode="dontAsk",
        setting_sources=[],
        strict_mcp_config=True,
        sandbox=DockerSandbox(
            os.getenv("AGNO_SANDBOX_IMAGE", "agno-sandbox:local"),
            network="isolated",
            subnet=os.environ.get("AGNO_SANDBOX_SUBNET", "172.30.0.0/22"),
            memory_mb=1024,
            checkpoints=FileCheckpointStore(
                Path.home() / ".agno" / "sandbox" / "checkpoints"
            ),
        ),
    )
    team = Team(
        id="sandboxed-team",
        name="Sandboxed Team",
        model="openai:gpt-6.1-terra",
        # Team also supports external agents at runtime.
        members=[engineer],  # type: ignore[list-item]
        instructions="""Ask the Sandboxed Engineer to handle all file operations.
Report the engineer's result briefly.""",
        add_history_to_context=True,
    )

    return AgentOS(
        id="sandboxed-team-os",
        teams=[team],
        db=db,
        queue=QueueConfig(durable=True, db=db),
        telemetry=False,
    )


if __name__ == "__main__":
    agent_os = create_agent_os()
    agent_os.serve(app=agent_os.get_app(), host="127.0.0.1", reload=False)
