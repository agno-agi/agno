"""Supply a fictional passenger name to a paused streaming team."""

from collections.abc import Iterable

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run import team as team_events
from agno.run.agent import RunErrorEvent as MemberError
from agno.team import Team
from agno.tools import tool


@tool(requires_user_input=True, user_input_fields=["passenger_name"])
def draft_flight(destination: str, date: str, passenger_name: str) -> str:
    """Prepare a flight draft without booking anything."""
    return f"Sample itinerary for {passenger_name}: {destination} on {date}."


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
        id="itinerary",
        name="Itinerary Assistant",
        model="openai:gpt-6.1-terra",
        tools=[draft_flight],
        instructions="""\
Call draft_flight once with the destination and date from the request.
The tool asks the user for a name. Do not invent one.
""",
        db=db,
    )
    team = Team(
        name="Travel Team",
        model="openai:gpt-6.1-terra",
        members=[assistant],
        db=db,
        instructions="""\
Delegate the flight draft to the Itinerary Assistant.
Return the draft without claiming a reservation.
""",
    )

    paused = show_stream(
        team.run(
            "Draft a sample flight to Tokyo for April 5, 2027.",
            stream=True,
            stream_events=True,
        )
    )
    if paused:
        for requirement in paused.active_requirements:
            if not requirement.needs_user_input or not requirement.user_input_schema:
                raise RuntimeError("Expected an input request.")
            call = requirement.tool_execution
            if (
                not call
                or not call.tool_args
                or not all(call.tool_args.get(key) for key in ("destination", "date"))
            ):
                raise RuntimeError("Missing itinerary details.")
            print(requirement.member_agent_name, call.tool_args)
            name = input("Fictional passenger name: ").strip()
            if not name:
                raise SystemExit("Stopped without supplying a passenger name.")
            requirement.provide_user_input({"passenger_name": name})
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
