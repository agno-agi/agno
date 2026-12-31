"""Serve a research team with --serve, then ask it a question from a second terminal."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.exceptions import RemoteServerUnavailableError
from agno.os import AgentOS
from agno.run.team import (
    RunCancelledEvent,
    RunCompletedEvent,
    RunContentEvent,
    RunErrorEvent,
)
from agno.team import RemoteTeam, Team

TEAM_ID = "research-team"


def create_app():
    researcher = Agent(
        name="Researcher",
        role="Explain a scientific concept with an everyday example.",
        model="openai:gpt-6.1-terra",
    )
    team = Team(
        id=TEAM_ID,
        name="Research Team",
        members=[researcher],
        model="openai:gpt-6.1-terra",
        instructions="""\
Ask the researcher for an example.
In two sentences, explain how it illustrates the concept.
""",
    )
    return AgentOS(teams=[team]).get_app()


async def ask(stream: bool) -> None:
    team = RemoteTeam(base_url="http://127.0.0.1:7778", team_id=TEAM_ID)
    question = "Why does a metal spoon feel colder than a wooden one?"
    if not stream:
        result = await team.arun(question)
        result.raise_for_status()
        print(result.content)
        return

    # Drain the stream. Cleanup can emit completion after cancellation.
    completed = False
    error = None
    async for event in team.arun(question, stream=True, stream_events=True):
        if isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
        elif isinstance(event, RunErrorEvent):
            error = event.content or "Remote team failed."
        elif isinstance(event, RunCancelledEvent):
            error = event.reason or "Remote team cancelled."
        elif isinstance(event, RunCompletedEvent):
            completed = True
    print()
    if error:
        raise RuntimeError(error)
    if not completed:
        raise RuntimeError("The stream ended before the team finished.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--serve", action="store_true", help="Start the local AgentOS server."
    )
    mode.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    args = parser.parse_args()

    if args.serve:
        import uvicorn

        uvicorn.run(create_app(), host="127.0.0.1", port=7778)
    else:
        try:
            asyncio.run(ask(args.stream))
        except RemoteServerUnavailableError as exc:
            raise SystemExit(
                "Start remote_team.py --serve in a second terminal."
            ) from exc
