"""Run the same three types of remote component through their A2A endpoints."""

import asyncio

from agno.agent import RemoteAgent
from agno.team import RemoteTeam
from agno.workflow import RemoteWorkflow


async def main() -> None:
    root = "http://127.0.0.1:7780/a2a"
    agent = RemoteAgent(
        base_url=f"{root}/agents/assistant-agent",
        agent_id="assistant-agent",
        protocol="a2a",
    )
    team = RemoteTeam(
        base_url=f"{root}/teams/research-team", team_id="research-team", protocol="a2a"
    )
    workflow = RemoteWorkflow(
        base_url=f"{root}/workflows/qa-workflow",
        workflow_id="qa-workflow",
        protocol="a2a",
    )

    answer = await agent.arun("What is 17 times 23?")
    answer.raise_for_status()
    print("Agent", answer.content)

    comparison = await team.arun("Compare CSV and JSON for nested records.")
    comparison.raise_for_status()
    print("Team", comparison.content)

    total = await workflow.arun("Calculate total sales of 120 and 80.")
    total.raise_for_status()
    print("Workflow", total.content)


if __name__ == "__main__":
    asyncio.run(main())
