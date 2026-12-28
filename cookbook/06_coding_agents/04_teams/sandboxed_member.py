"""Keep a Claude team member's handoff note between two Docker turns.

This example requires the Docker runtime image and PostgreSQL.
See README.md for setup and persistent storage.
"""

import os
from pathlib import Path
from uuid import uuid4

from agno.agents.claude import ClaudeAgent
from agno.db.postgres import PostgresDb
from agno.sandbox.checkpoint import FileCheckpointStore
from agno.sandbox.docker import DockerSandbox
from agno.team import Team

if __name__ == "__main__":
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
        db=db,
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
        db=db,
    )

    session_id = "sandboxed-team-" + uuid4().hex[:8]

    team.print_response(
        "Write handoff.txt with the release name Bluebird and the task 'check shipping'. Report the filename.",
        session_id=session_id,
        stream=True,
        show_member_responses=True,
    )
    team.print_response(
        "Read handoff.txt, add 'check returns', then report the release name and both tasks.",
        session_id=session_id,
        stream=True,
        show_member_responses=True,
    )
