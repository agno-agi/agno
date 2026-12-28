"""Open the same attachment before and after a container replacement.

Claude calls can incur charges.
See README.md for setup, storage and expected output.
"""

import base64
import os
from pathlib import Path
from uuid import uuid4

from agno.agents.claude import ClaudeAgent
from agno.db.postgres import PostgresDb
from agno.media import File, Image
from agno.run.base import RunStatus
from agno.sandbox.checkpoint import FileCheckpointStore
from agno.sandbox.coordinator import SandboxCoordinator
from agno.sandbox.docker import DockerSandbox

if __name__ == "__main__":
    if not (os.getenv("ANTHROPIC_API_KEY") or os.getenv("CLAUDE_CODE_OAUTH_TOKEN")):
        raise SystemExit(
            "Set ANTHROPIC_API_KEY or CLAUDE_CODE_OAUTH_TOKEN for the Docker runtime."
        )
    # A 32x32 solid red PNG, so the example needs no image on disk.
    RED_SQUARE = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAIAAAD8GO2jAAAAJ0lEQVR42u3NsQkAAAjAsP7/tF7hIASyp6lTCQQCgUAgEAgEgi/BAjLD/C5w/SM9AAAAAElFTkSuQmCC"
    )

    db = PostgresDb(
        db_url=os.getenv(
            "AGNO_SANDBOX_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"
        )
    )
    checkpoints = FileCheckpointStore(Path.home() / ".agno" / "sandbox" / "checkpoints")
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
        id="reader",
        model="claude-sonnet-5-5",
        permission_mode="dontAsk",
        tools=["Read"],
        allowed_tools=["Read"],
        strict_mcp_config=True,
        setting_sources=[],
        max_turns=6,
        db=db,
        sandbox=sandbox,
    )
    session_id = "sandbox-attachments-" + uuid4().hex[:8]

    try:
        first = agent.run(
            "What colour is the attached image, and what is the release date in the attached notes? "
            "Answer in one line.",
            session_id=session_id,
            images=[Image(content=RED_SQUARE, format="png")],
            files=[
                File(
                    content=b"Release date: 2026-11-02\nOwner: platform team\n",
                    filename="release-notes.txt",
                )
            ],
        )
        if first.status != RunStatus.completed:
            raise SystemExit(f"First turn ended with {first.status.value}.")
        print("Turn 1:", first.content)
        # Retire only this session's warm computer. The next turn restores its checkpoint.
        coordinator.retire_computer(session_id, agent_id=agent.get_id())

        # No attachments are sent on the second turn.
        second = agent.run(
            "Use Read to reopen the file. Who owns the release, according to the notes I sent earlier? Answer with the owner only.",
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
