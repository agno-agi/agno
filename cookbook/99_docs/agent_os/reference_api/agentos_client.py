"""Discover an AgentOS workflow and read back its saved run."""

import asyncio
from os import getenv

from agno.client import AgentOSClient


async def main() -> None:
    key = getenv("OS_SECURITY_KEY")
    if not key:
        raise SystemExit("Set OS_SECURITY_KEY to the same value as the server.")
    headers = {"Authorization": f"Bearer {key}"}
    client = AgentOSClient(base_url="http://127.0.0.1:7777", headers=headers)

    config = await client.aget_config()
    print("Connected to", config.name or config.os_id)
    print("Agents", [agent.id for agent in config.agents])
    print("Teams", [team.id for team in config.teams])
    print("Workflows", [workflow.id for workflow in config.workflows])

    workflow_id = "reference-workflow"
    run = await client.run_workflow(workflow_id=workflow_id, message="Ready for review")
    run.raise_for_status()
    if not run.run_id or not run.session_id:
        raise RuntimeError("The server did not return the run and session IDs.")
    print("Run", run.run_id, "in session", run.session_id)

    saved = await client.get_workflow_run(
        workflow_id=workflow_id, run_id=run.run_id, session_id=run.session_id
    )
    saved.raise_for_status()
    print("Saved reply", saved.content)


if __name__ == "__main__":
    asyncio.run(main())
