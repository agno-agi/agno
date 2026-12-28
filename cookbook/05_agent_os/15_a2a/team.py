"""Serve a research team over A2A or call the running team with --demo."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.client.a2a import A2AClient
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.team import Team
from fastapi import FastAPI

TEAM_URL = "http://127.0.0.1:7779/a2a/teams/research-team"


def create_app() -> FastAPI:
    db = SqliteDb(
        id="a2a-team-db",
        db_file="tmp/a2a_team.db",
    )

    researcher = Agent(
        id="a2a-researcher",
        name="Researcher",
        role="Identify the important facts and tradeoffs.",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="Analyze the request and return concise factual notes.",
    )

    writer = Agent(
        id="a2a-writer",
        name="Writer",
        role="Turn research notes into a clear response.",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="Write a compact answer from the available research.",
    )

    research_team = Team(
        id="research-team",
        name="Research Team",
        description="A two-member team that researches and writes concise answers.",
        model="openai:gpt-6.1-terra",
        members=[researcher, writer],
        db=db,
        instructions="""\
Delegate fact finding to the Researcher.
Delegate final wording to the Writer.
Return one concise combined answer.""",
        show_members_responses=True,
    )

    agent_os = AgentOS(
        id="a2a-team-os",
        description="AgentOS exposing a Team through A2A.",
        teams=[research_team],
        a2a_interface=True,
    )
    return agent_os.get_app()


async def run_demo() -> None:
    """Discover and call the Team through its entity-scoped A2A URL."""
    client = A2AClient(TEAM_URL, timeout=90)
    card = await client.aget_agent_card()
    if card is None:
        raise RuntimeError(f"No Team card found at {TEAM_URL}")

    result = await client.send_message(
        "Give two practical reasons to keep API examples small."
    )
    if not result.is_completed:
        raise RuntimeError(f"Team task ended with status {result.status}")

    print(f"Team card: {card.name}")
    print(f"Team endpoint: {card.url}")
    print(f"Task ID: {result.task_id}")
    print(f"Response: {result.content}")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Call the running server")
    if parser.parse_args().demo:
        asyncio.run(run_demo())
    else:
        import uvicorn

        uvicorn.run(create_app(), host="127.0.0.1", port=7779)
