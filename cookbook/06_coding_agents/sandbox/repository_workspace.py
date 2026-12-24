"""Run a sandboxed Codex engineer with a repository ready in its workspace.

The repository is cloned into /workspace/<name> before the turn, one branch and one commit deep, and
the agent starts inside it. With no branch named, the repository's own default branch is cloned. The
agent can still clone any other repository its GitHub token reaches.

Prerequisites: Docker, PostgreSQL (./cookbook/scripts/run_pgvector.sh), OPENAI_API_KEY, and a sandbox
image built from this checkout:

    .venvs/demo/bin/python cookbook/06_coding_agents/sandbox/build_image.py --tag agno-sandbox:local

Optional: REPOSITORY_URL (a public repository needs no token), REPOSITORY_BRANCH, ENGINEER_SESSION_ID
to continue a session, SANDBOX_DATABASE_URL, SANDBOX_IMAGE and SANDBOX_CHECKPOINTS.

Run: .venvs/demo/bin/python cookbook/06_coding_agents/sandbox/repository_workspace.py
"""

from os import environ
from uuid import uuid4

from agno.agents.codex import CodexAgent
from agno.db.postgres import PostgresDb
from agno.sandbox import Repository
from agno.sandbox.checkpoint import FileCheckpointStore
from agno.sandbox.docker import DockerSandbox

if __name__ == "__main__":
    engineer = CodexAgent(
        id="product-engineer",
        name="Product Engineer",
        db=PostgresDb(
            db_url=environ.get(
                "SANDBOX_DATABASE_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"
            )
        ),
        sandbox=DockerSandbox(
            image=environ.get("SANDBOX_IMAGE", "agno-sandbox:local"),
            network="isolated",
            workspace_mb=1024,
            checkpoints=FileCheckpointStore(
                environ.get("SANDBOX_CHECKPOINTS", "tmp/repository-workspace")
            ),
        ),
        repositories=[
            Repository(
                url=environ.get(
                    "REPOSITORY_URL", "https://github.com/octocat/Hello-World"
                ),
                branch=environ.get("REPOSITORY_BRANCH"),
            )
        ],
        # Codex's own command sandbox cannot start inside a sandbox container; the container is the boundary.
        sandbox_mode="full-access",
        instructions="Inspect the repository, run its checks if it has any, and report actual results. Do not push, merge or deploy.",
    )

    result = engineer.run(
        "Inspect this repository: what it is, its branch and latest commit, and any checks you ran.",
        session_id=environ.get("ENGINEER_SESSION_ID", "engineer-" + uuid4().hex[:8]),
    )
    print(result.content)
    # Each repository the turn ended on: its folder, URL, branch and commit.
    print((result.metadata or {}).get("sandbox", {}).get("repositories"))
