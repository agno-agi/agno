"""Inspect a coding agent's public repositories through Super Agent's run tools.

Choose prepared, on-demand, missing or edit. Only edit takes a second turn.
See README.md for the Docker image, PostgreSQL and Claude setup.
"""

import argparse
import asyncio
import json
import os
from pathlib import Path
from uuid import uuid4

from agno.agents.claude import ClaudeAgent
from agno.db.postgres import PostgresDb
from agno.os import AgentOS
from agno.os.manager.background_runs import BackgroundRunTools
from agno.run import RunContext
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.sandbox import Repository
from agno.sandbox.checkpoint import FileCheckpointStore
from agno.sandbox.docker import DockerSandbox

HELLO_WORLD = "https://github.com/octocat/Hello-World"
SPOON_KNIFE = "https://github.com/octocat/Spoon-Knife"
MISSING = "https://github.com/octocat/this-repository-does-not-exist"


CLONE = f"git clone {HELLO_WORLD} /workspace/Hello-World"


async def main(mode: str) -> None:
    repositories = [Repository(HELLO_WORLD), Repository(SPOON_KNIFE, branch="main")]
    tools = ["Read"]
    allowed_tools = ["Read"]
    message = "Read /workspace/Hello-World/README and quote its first line."
    if mode == "on-demand":
        repositories = []
        tools.append("Bash")
        allowed_tools.append(f"Bash({CLONE})")
        message = f"Run exactly this command first: {CLONE}\n{message}"
    elif mode == "missing":
        repositories = [Repository(MISSING)]
        message = "If the repository is unavailable, explain why. Do not retry."
    elif mode == "edit":
        tools.append("Edit")
        allowed_tools.append("Edit")

    db = PostgresDb(
        db_url=os.getenv(
            "SANDBOX_DATABASE_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"
        ),
        db_schema="sandbox_clone_" + uuid4().hex[:8],
    )
    checkpoints = FileCheckpointStore(
        Path(os.getenv("SANDBOX_CHECKPOINTS", "tmp/clone-any-repository"))
    )
    sandbox = DockerSandbox(
        os.getenv("SANDBOX_IMAGE", "agno-sandbox:local"),
        namespace="clone-any-repository",
        network="isolated",
        workspace_mb=1024,
        execution_timeout=900,
        checkpoints=checkpoints,
    )

    agent = ClaudeAgent(
        id="engineer",
        db=db,
        sandbox=sandbox,
        repositories=repositories,
        tools=tools,
        allowed_tools=allowed_tools,
        permission_mode="dontAsk",
        setting_sources=[],
        strict_mcp_config=True,
        max_turns=6,
    )
    agent_os = AgentOS(
        id="clone-any-repository", agents=[agent], db=db, telemetry=False
    )
    runner = BackgroundRunTools(agent_os, sandbox_changes=True, include_agents=[agent])
    conversation = RunContext(
        run_id="cookbook",
        session_id="chat-" + uuid4().hex[:8],
        user_id="cookbook-user",
        session_state={},
    )

    async def run(prompt: str) -> dict:
        reply = json.loads(
            await runner.arun_agent("engineer", prompt, _agno_run_context=conversation)
        )
        if "error" in reply:
            raise RuntimeError(reply["error"])
        result = db.get_run(reply["run_id"])
        if not isinstance(result, RunOutput) or result.status != RunStatus.completed:
            raise RuntimeError(f"No completed run found for {reply['run_id']}.")
        print(reply["content"])
        return (result.metadata or {}).get("sandbox") or {}

    for row in json.loads(runner.list_agents())["agents"]:
        print(f"{row['id']} has {row['repository_access']} access")

    workspace = await run(message)
    cloned = workspace.get("repositories") or []
    for repo in cloned:
        print(
            f"{repo['path']} on {repo.get('branch', 'detached HEAD')} at {repo['commit'][:12]}"
        )
    for failure in workspace.get("repositories_not_cloned") or []:
        print(f"Could not clone {failure['url']}: {failure['error']}")

    if mode != "missing" and not any(
        repo["path"] == "/workspace/Hello-World" for repo in cloned
    ):
        raise RuntimeError("The sandbox did not record the Hello-World clone.")

    if mode == "edit":
        # The same conversation restores the first turn's workspace.
        await run(
            "Read /workspace/Hello-World/README and append one line, "
            "'Edited in a sandbox.' Leave the change uncommitted."
        )
        changes = json.loads(
            await runner.aread_sandbox_changes(
                agent_id="engineer",
                repository="Hello-World",
                _agno_run_context=conversation,
            )
        )
        if "error" in changes:
            raise RuntimeError(changes["error"])
        print(f"Changes since {changes['base_commit'][:12]}")
        print(changes["diff"] or "No changes recorded.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode",
        choices=["prepared", "on-demand", "missing", "edit"],
        default="prepared",
    )
    asyncio.run(main(parser.parse_args().mode))
