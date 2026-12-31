"""Resume a team stream after reviewing the leader's staging simulation."""

from collections.abc import Iterable

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run import team as team_events
from agno.run.agent import RunErrorEvent as MemberError
from agno.team import Team
from agno.tools import tool


@tool(requires_confirmation=True)
def stage_release(service: str, environment: str) -> str:
    """Simulate a release to a staging environment."""
    return f"Simulation only. Deployed {service} to {environment}."


def show_stream(events: Iterable[object]) -> team_events.RunPausedEvent | None:
    """Display the leader's reply and pause only on a team event."""
    outcome = None
    for event in events:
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


if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/team_decisions.db")
    reviewer = Agent(
        id="reviewer",
        name="Readiness Reviewer",
        model="openai:gpt-6.1-terra",
        role="Summarize the supplied release checks when asked.",
        db=db,
    )
    team = Team(
        name="Release Team",
        model="openai:gpt-6.1-terra",
        members=[reviewer],
        tools=[stage_release],
        db=db,
        instructions="""\
Use your own stage_release tool for the sample deployment.
The reviewer can explain checks but cannot deploy. Respect a rejection without retrying.
""",
    )

    paused = show_stream(
        team.run(
            "The sample tests passed. Simulate deploying the auth service to staging.",
            stream=True,
            stream_events=True,
        )
    )
    if paused:
        for requirement in paused.active_requirements:
            call = requirement.tool_execution
            if not requirement.needs_confirmation or not call:
                raise RuntimeError("Expected a tool confirmation.")
            print("Team leader", call.tool_name, call.tool_args)
            if input("Approve the leader's simulation? [y/N] ").strip().lower() == "y":
                requirement.confirm()
                print("Approved.")
            else:
                requirement.reject(note="The reviewer declined the staging release.")
                print("Declined.")
        resumed = team.continue_run(
            run_id=paused.run_id,
            session_id=paused.session_id,
            requirements=paused.requirements,
            stream=True,
            stream_events=True,
        )
        if show_stream(resumed):
            raise RuntimeError("A second pause needs a separate decision.")
    else:
        print("No pause requested.")
