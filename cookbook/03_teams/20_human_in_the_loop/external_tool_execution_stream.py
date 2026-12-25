"""Resume a stream with a file listing supplied by the calling application."""

from collections.abc import Iterable

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run import team as team_events
from agno.run.agent import RunErrorEvent as MemberError
from agno.team import Team
from agno.tools import tool


@tool(external_execution=True)
def list_files(folder: str) -> str:
    """Request the names in a sample folder from the caller."""
    raise RuntimeError("The caller provides the file list.")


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
        id="files",
        name="File Assistant",
        model="openai:gpt-6.1-terra",
        tools=[list_files],
        instructions="""\
Use list_files once with the requested folder name.
If the caller declines access, stop and report that outcome.
""",
        db=db,
    )
    team = Team(
        name="Operations",
        model="openai:gpt-6.1-terra",
        members=[assistant],
        db=db,
        instructions="""\
Ask the File Assistant to list the sample files.
Report only the returned names or the refusal. Do not retry.
""",
    )

    paused = show_stream(
        team.run(
            "Which files are in the sample folder named reports?",
            stream=True,
            stream_events=True,
        )
    )
    if paused:
        for requirement in paused.active_requirements:
            call = requirement.tool_execution
            if (
                not requirement.needs_external_execution
                or not call
                or call.tool_name != "list_files"
            ):
                raise RuntimeError("Unexpected external request.")
            print(requirement.member_agent_name, call.tool_name, call.tool_args)
            # Only the caller's sample folder is available.
            if call.tool_args == {"folder": "reports"}:
                listing = "april.csv, may.csv"
            else:
                listing = "Access declined. Only reports is available."
            print("Caller returned:", listing)
            requirement.set_external_execution_result(listing)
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
