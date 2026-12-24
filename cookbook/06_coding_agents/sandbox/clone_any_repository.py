"""Coding agents in a sandbox start with no repository and clone what the work needs.

Each step runs a sandboxed Claude Code agent through the tools Super Agent uses, and checks the result:

1. The agent list says where each coding agent works, what it has ready, and whether it can change files.
2. The start-up report says what the sandbox's GitHub token reaches. The token is never logged.
3. An agent with no repository clones the one the work names.
4. repositories=[...] clones each listed repository into /workspace/<name>. With no branch named, a
   repository is cloned at its own default branch.
5. A second turn edits and commits in the same session, on a restored sandbox.
6. read_sandbox_changes shows that edit against the commit the clone started from.
7. A repository that cannot be cloned does not fail the run: the run says why.

Prerequisites: Docker, PostgreSQL (./cookbook/scripts/run_pgvector.sh), ANTHROPIC_API_KEY, and a
sandbox image built from this checkout:

    python cookbook/06_coding_agents/sandbox/build_image.py --tag agno-sandbox:local

No GitHub token is needed: every repository here is public.

Run: python cookbook/06_coding_agents/sandbox/clone_any_repository.py
"""

import asyncio
import json
import os
from uuid import uuid4

from agno.agents.claude import ClaudeAgent
from agno.agents.codex import CodexAgent
from agno.db.postgres import PostgresDb
from agno.os import AgentOS
from agno.os.manager.background_runs import BackgroundRunTools
from agno.run import RunContext
from agno.sandbox import Repository
from agno.sandbox.checkpoint import FileCheckpointStore
from agno.sandbox.docker import DockerSandbox
from agno.sandbox.repository import alog_access

HELLO_WORLD = "https://github.com/octocat/Hello-World"
SPOON_KNIFE = "https://github.com/octocat/Spoon-Knife"
MISSING = "https://github.com/octocat/this-repository-does-not-exist"


def paths(sandbox_metadata: dict) -> dict:
    return {item["path"]: item for item in sandbox_metadata.get("repositories") or []}


async def main() -> None:
    db = PostgresDb(
        db_url=os.getenv(
            "DATABASE_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"
        ),
        db_schema="sandbox_clone_" + uuid4().hex[:8],
    )
    checkpoints = FileCheckpointStore(
        os.getenv("SANDBOX_CHECKPOINTS", "tmp/clone-any-repository")
    )
    sandbox = DockerSandbox(
        os.getenv("SANDBOX_IMAGE", "agno-sandbox:local"),
        namespace="clone-any-repository",
        network="isolated",
        workspace_mb=1024,
        execution_timeout=900,
        checkpoints=checkpoints,
    )

    def coding_agent(agent_id: str, **settings) -> ClaudeAgent:
        # The sandbox is the boundary, so by default the agent runs its own commands without asking.
        settings = {"permission_mode": "bypassPermissions", "max_turns": 15, **settings}
        return ClaudeAgent(id=agent_id, db=db, sandbox=sandbox, **settings)

    # No repository: it clones what the work names.
    explorer = coding_agent("explorer")
    # Two ready repositories. Hello-World names no branch, so its own default branch, master, is cloned.
    engineer = coding_agent(
        "engineer",
        repositories=[Repository(HELLO_WORLD), Repository(SPOON_KNIFE, branch="main")],
    )
    # A ready repository that does not exist.
    unlucky = coding_agent("unlucky", repositories=[Repository(MISSING)])
    # Listed only, never run: plan mode changes no file, and Codex with no sandbox mode uses whatever
    # policy is configured where it runs.
    reviewer = coding_agent(
        "reviewer", repositories=[Repository(HELLO_WORLD)], permission_mode="plan"
    )
    codex = CodexAgent(id="codex-unset", db=db, sandbox=sandbox)

    agents = [explorer, engineer, unlucky, reviewer, codex]
    agent_os = AgentOS(id="clone-any-repository", agents=agents, db=db, telemetry=False)
    # The run and read tools Super Agent uses, over these agents.
    tools = BackgroundRunTools(agent_os, sandbox_changes=True, include_agents=agents)
    # One conversation: each agent it runs continues its own session in it.
    conversation = RunContext(
        run_id="cookbook",
        session_id="chat-" + uuid4().hex[:8],
        user_id="cookbook-user",
        session_state={},
    )

    async def run(agent: ClaudeAgent, message: str) -> dict:
        """Run the agent in this conversation, and return what its sandbox recorded."""
        reply = json.loads(
            await tools.arun_agent(agent.id, message, _agno_run_context=conversation)
        )
        assert "error" not in reply, reply
        print(reply["content"])
        stored = agent.db.get_run(reply["run_id"])
        assert stored is not None and str(stored.status).lower().endswith(
            "completed"
        ), stored and stored.status
        return (stored.metadata or {}).get("sandbox") or {}

    print("\n1. What the agent list says of each coding agent")
    listed = {row["id"]: row for row in json.loads(tools.list_agents())["agents"]}
    for agent_id in ("explorer", "engineer", "unlucky", "reviewer", "codex-unset"):
        row = listed[agent_id]
        print(
            f"   {agent_id}: {row['coding_agent']}, access {row['repository_access']}"
        )
    assert listed["explorer"]["coding_agent"] == {"sandbox": True, "repositories": []}
    assert [
        item["url"] for item in listed["engineer"]["coding_agent"]["repositories"]
    ] == [HELLO_WORLD, SPOON_KNIFE]
    assert listed["engineer"]["repository_access"] == "edit"
    assert listed["reviewer"]["repository_access"] == "read-only"
    assert listed["codex-unset"]["repository_access"] == "unknown"

    print("\n2. What the sandbox's GitHub token reaches")
    await alog_access([explorer, engineer, unlucky])

    print("\n3. An agent with no repository clones the one the work names")
    cloned = await run(
        explorer,
        f"Clone {HELLO_WORLD} into /workspace with git, then reply with the first line of its README only.",
    )
    assert "/workspace/Hello-World" in paths(cloned), cloned

    print("\n4. Two ready repositories, cloned before the turn")
    ready = await run(
        engineer,
        "Run these commands and reply with their raw output only: pwd; "
        'for d in /workspace/*/; do echo "$d $(git -C "$d" branch --show-current)"; done',
    )
    prepared = paths(ready)
    assert set(prepared) == {"/workspace/Hello-World", "/workspace/Spoon-Knife"}, ready
    assert prepared["/workspace/Hello-World"]["branch"] == "master"
    started_at = prepared["/workspace/Hello-World"]["commit"]

    print("\n5. A second turn edits and commits, on the restored sandbox")
    await run(
        engineer,
        "In /workspace/Hello-World, create the branch agno-cookbook, append the line "
        "'Edited in a sandbox.' to README, and commit it. Reply with the new commit's id only.",
    )

    print("\n6. What the engineer changed, read the way Super Agent reads it")
    changes = json.loads(
        await tools.aread_sandbox_changes(
            agent_id="engineer",
            repository="Hello-World",
            _agno_run_context=conversation,
        )
    )
    assert "error" not in changes, changes
    print(
        f"   branch {changes['branch']}, base {changes['base_commit'][:12]}, files "
        f"{[entry['path'] for entry in changes['changed_files']]}"
    )
    print(changes["diff"])
    assert changes["base_commit"] == started_at
    assert [entry["path"] for entry in changes["changed_files"]] == ["README"]
    assert "+Edited in a sandbox." in changes["diff"]

    print("\n7. A repository that cannot be cloned does not fail the run")
    missed = await run(unlucky, "Reply with the output of: ls /workspace")
    print(f"   not cloned: {missed.get('repositories_not_cloned')}")
    assert [item["url"] for item in missed.get("repositories_not_cloned") or []] == [
        MISSING
    ]

    print("\nAll seven checks passed")


if __name__ == "__main__":
    asyncio.run(main())
