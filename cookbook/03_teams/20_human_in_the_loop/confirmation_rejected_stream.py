"""Reject a member's removal request and resume the same team stream."""

from collections.abc import Iterable

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run import team as team_events
from agno.run.agent import RunErrorEvent as MemberError
from agno.team import Team
from agno.tools import tool


@tool(requires_confirmation=True)
def remove_account(username: str) -> str:
    """Simulate removing a test account."""
    return f"Simulation only. Removed {username}."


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
    assistant = Agent(
        id="accounts",
        name="Account Assistant",
        model="openai:gpt-6.1-terra",
        tools=[remove_account],
        instructions="""\
Call remove_account once for a removal request.
Respect a rejection and explain the reason without trying again.
""",
        db=db,
    )
    team = Team(
        name="Support",
        model="openai:gpt-6.1-terra",
        members=[assistant],
        db=db,
        instructions="""\
Delegate account removal to the Account Assistant.
Report its decision. Never retry a rejected request.
""",
    )

    paused = show_stream(
        team.run(
            "Remove the demo-editor account from the sample directory.",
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
            reason = "Only a manager can approve an account removal."
            requirement.reject(note=reason)
            print("Declined.", reason)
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
