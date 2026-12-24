"""Continue a Claude workflow step on its Docker computer.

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
from agno.workflow import Step, Workflow

if __name__ == "__main__":
    db = PostgresDb(
        db_url=os.getenv(
            "AGNO_SANDBOX_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"
        )
    )

    engineer = ClaudeAgent(
        id="sandboxed-engineer",
        name="Sandboxed Engineer",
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
    workflow = Workflow(
        id="sandboxed-step",
        name="Sandboxed Step",
        steps=[Step(name="engineer", agent=engineer)],
        db=db,
    )

    session_id = "sandboxed-step-" + uuid4().hex[:8]

    workflow.print_response(
        "Write handoff.txt with the release name Bluebird and the task 'check shipping'. Report the filename.",
        session_id=session_id,
        stream=True,
    )
    workflow.print_response(
        "Read handoff.txt, add 'check returns', then report the release name and both tasks.",
        session_id=session_id,
        stream=True,
    )
