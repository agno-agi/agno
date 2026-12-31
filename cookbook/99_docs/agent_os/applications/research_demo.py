"""Serve a docs assistant and a web research team on a dedicated Postgres database."""

import argparse
from os import getenv

import uvicorn
from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.knowledge.embedder.openai import OpenAIEmbedder
from agno.knowledge.knowledge import Knowledge
from agno.os import AgentOS, AgentOSSettings
from agno.team import Team
from agno.tools.mcp import MCPTools
from agno.tools.websearch import WebSearchTools
from agno.vectordb.pgvector import PgVector
from fastapi import FastAPI


def create_app(*, seed: bool = False) -> FastAPI:
    url = getenv("AGENTOS_DEMO_DB_URL")
    key = getenv("OS_SECURITY_KEY")
    if not url or not key:
        raise ValueError("Set AGENTOS_DEMO_DB_URL and OS_SECURITY_KEY for this demo.")

    db = PostgresDb(db_url=url)
    notes = Knowledge(
        name="Workshop Notes",
        content_db=db,
        vector_db=PgVector(
            db=db,
            table_name="agentos_workshop_notes",
            embedder=OpenAIEmbedder(id="text-embedding-3-small"),
        ),
    )
    if seed:
        notes.insert(
            name="Workshop schedule",
            text_content="The AgentOS workshop starts at 10 am in the Cedar room.",
            skip_if_exists=True,
        )
        if not any(
            "Cedar" in doc.content for doc in notes.search("Where is the workshop?")
        ):
            raise RuntimeError("Could not retrieve the workshop note from pgvector.")

    assistant = Agent(
        id="workshop-assistant",
        model="openai:gpt-6.1-terra",
        knowledge=notes,
        search_knowledge=True,
        tools=[MCPTools(url="https://docs.agno.com/mcp")],
        instructions="""Search the workshop notes for event details.
For framework questions, search the Agno docs and include links.""",
    )
    researcher = Agent(
        name="Researcher",
        role="Search the web for public technical references and include links.",
        model="openai:gpt-6.1-terra",
        tools=[WebSearchTools()],
    )
    writer = Agent(
        name="Writer",
        role="Summarize the evidence in three bullets and preserve the source links.",
        model="openai:gpt-6.1-terra",
    )
    team = Team(
        id="research-team",
        model="openai:gpt-6.1-terra",
        members=[researcher, writer],
        instructions="Ask the Researcher for sources, then give the notes to the Writer.",
    )
    return AgentOS(
        id="workshop-demo",
        db=db,
        agents=[assistant],
        teams=[team],
        knowledge=[notes],
        settings=AgentOSSettings(os_security_key=key),
    ).get_app()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", action="store_true", help="Index one workshop note.")
    args = parser.parse_args()
    uvicorn.run(create_app(seed=args.seed), host="127.0.0.1", port=7777)
