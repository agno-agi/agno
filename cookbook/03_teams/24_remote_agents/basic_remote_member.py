"""Combine a remote Explorer with a local Summarizer. Start with --serve."""

import argparse
import asyncio

from agno.agent import Agent
from agno.agent.remote import RemoteAgent
from agno.exceptions import RemoteServerUnavailableError
from agno.run import team as team_events
from agno.run.agent import RunErrorEvent as MemberError
from agno.run.agent import RunOutput
from agno.team import Team


def list_sample_files() -> str:
    """Return the names in a fictional repository."""
    return "app.py, orders.py, test_orders.py, README.md"


def serve() -> None:
    import uvicorn
    from agno.os import AgentOS

    explorer = Agent(
        id="explorer",
        name="Explorer",
        model="openai:gpt-6.1-terra",
        tools=[list_sample_files],
        instructions="""\
Use list_sample_files to determine the main programming language.
Cite the filenames that support your conclusion.
""",
    )
    app = AgentOS(agents=[explorer]).get_app()
    uvicorn.run(app, host="127.0.0.1", port=7777)


async def main() -> None:
    explorer = RemoteAgent(
        base_url="http://127.0.0.1:7777", agent_id="explorer", timeout=30
    )
    try:
        await explorer.refresh_config()
    except RemoteServerUnavailableError as exc:
        raise SystemExit(
            "Start this script with --serve in another terminal first."
        ) from exc

    summarizer = Agent(
        id="summarizer",
        name="Summarizer",
        model="openai:gpt-6.1-terra",
        instructions="Summarize the supplied findings in one sentence.",
    )
    team = Team(
        name="Repository Review",
        model="openai:gpt-6.1-terra",
        # Async teams can delegate to RemoteAgent, which the current type hint omits.
        members=[explorer, summarizer],  # type: ignore[list-item]
        instructions="""\
Ask Explorer to identify the main language in the sample repository.
Pass its findings to Summarizer. Return that one-sentence summary.
""",
    )
    async for event in team.arun(
        "What language does this sample project use?", stream=True, stream_events=True
    ):
        if isinstance(event, (team_events.RunErrorEvent, MemberError)):
            raise RuntimeError(event.content)
        if isinstance(event, team_events.RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
        if isinstance(event, team_events.RunCompletedEvent):
            print()
            if not event.member_responses:
                print("The leader answered without delegating.")
            for member in event.member_responses:
                member.raise_for_status()
                if isinstance(member, RunOutput):
                    print(member.agent_name, member.content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--serve", action="store_true", help="Start Explorer on the loopback interface."
    )
    if parser.parse_args().serve:
        serve()
    else:
        asyncio.run(main())
