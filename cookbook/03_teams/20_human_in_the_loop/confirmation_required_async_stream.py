"""Review a member's release simulation during an asynchronous team stream."""

import asyncio
from collections.abc import AsyncIterable

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run import team as team_events
from agno.run.agent import RunErrorEvent as MemberError
from agno.team import Team
from agno.tools import tool


@tool(requires_confirmation=True)
def simulate_deployment(app: str, version: str) -> str:
    """Simulate deploying a release without contacting any service."""
    return f"Simulation only. Deployed {app} version {version} to production."


async def show_stream(
    events: AsyncIterable[object],
) -> team_events.RunPausedEvent | None:
    """Display the leader's reply and pause only on a team event."""
    outcome = None
    async for event in events:
        if isinstance(event, team_events.RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
        elif isinstance(event, (team_events.RunErrorEvent, MemberError)):
            raise RuntimeError(str(event.content))
        elif isinstance(
            event, (team_events.RunPausedEvent, team_events.RunCompletedEvent)
        ):
            outcome = event

    print()
    if isinstance(outcome, team_events.RunPausedEvent):
        return outcome
    if outcome is None:
        raise RuntimeError("The team stream ended without a result.")
    for member in outcome.member_responses:
        member.raise_for_status()
    return None


async def main() -> None:
    db = SqliteDb(db_file="tmp/team_decisions.db")
    assistant = Agent(
        id="release",
        name="Release Assistant",
        model="openai:gpt-6.1-terra",
        tools=[simulate_deployment],
        instructions="""\
Use simulate_deployment for a proposed release.
Respect a rejection without retrying. Always label the result as a simulation.
""",
        db=db,
    )
    team = Team(
        name="Operations",
        model="openai:gpt-6.1-terra",
        members=[assistant],
        db=db,
        instructions="""\
Delegate the release simulation to the Release Assistant.
Report the result, including any rejection. Never retry a declined request.
""",
    )

    paused = await show_stream(
        team.arun(
            "Simulate a production deployment of payments version 2.1.",
            stream=True,
            stream_events=True,
        )
    )
    if paused:
        for requirement in paused.active_requirements:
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
        resumed = team.acontinue_run(
            run_id=paused.run_id,
            session_id=paused.session_id,
            requirements=paused.requirements,
            stream=True,
            stream_events=True,
        )
        if await show_stream(resumed):
            raise RuntimeError("A second pause needs a separate decision.")
    else:
        print("No pause requested.")


if __name__ == "__main__":
    asyncio.run(main())
