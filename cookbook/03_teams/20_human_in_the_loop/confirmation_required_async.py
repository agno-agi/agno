"""Review a member's simulated deployment during an asynchronous team run."""

import asyncio

from agno.agent import Agent
from agno.team import Team
from agno.tools import tool


@tool(requires_confirmation=True)
def simulate_deployment(app: str, version: str) -> str:
    """Simulate deploying a release without contacting any service."""
    return f"Simulation only. Deployed {app} version {version} to production."


async def main() -> None:
    assistant = Agent(
        id="release",
        name="Release Assistant",
        model="openai:gpt-6.1-terra",
        tools=[simulate_deployment],
        instructions="""\
Use simulate_deployment for a proposed release.
Respect a rejection without retrying. Always label the result as a simulation.
""",
    )
    team = Team(
        name="Operations",
        model="openai:gpt-6.1-terra",
        members=[assistant],
        instructions="""\
Delegate the release simulation to the Release Assistant.
Report the result, including any rejection. Never retry a declined request.
""",
    )

    result = await team.arun(
        "Simulate a production deployment of payments version 2.1."
    )
    if result.is_paused:
        for requirement in result.active_requirements:
            call = requirement.tool_execution
            if not requirement.needs_confirmation or not call:
                raise RuntimeError("Expected a tool confirmation.")
            print(requirement.member_agent_name, call.tool_name, call.tool_args)
            answer = await asyncio.to_thread(input, "Approve this simulation? [y/N] ")
            if answer.strip().lower() == "y":
                requirement.confirm()
                print("Approved.")
            else:
                requirement.reject(note="The reviewer declined the release.")
                print("Declined.")
        result = await team.acontinue_run(result)
    else:
        print("No pause requested.")

    result.raise_for_status()
    for member in result.member_responses:
        member.raise_for_status()
    print(result.content)


if __name__ == "__main__":
    asyncio.run(main())
