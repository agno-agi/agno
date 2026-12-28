"""Compare asking for a release draft now with approving a proposed task."""

from os import getenv

import uvicorn
from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.goals import GoalsConfig
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, OSManager, QueueConfig
from agno.registry import Registry
from fastapi import FastAPI


def app() -> FastAPI:
    db = PostgresDb(
        db_url=getenv("COMPANY_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"),
        db_schema="company_release_chat",
    )
    writer = Agent(
        id="release-writer",
        name="Release Writer",
        description="Drafts release notes from supplied changes.",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""\
Group the supplied changes under Added, Changed and Fixed.
Write one line per change. Include only facts from the brief.
""",
    )

    model = OpenAIResponses(id="gpt-6.1-terra")
    agent_os = AgentOS(
        telemetry=False,
        id="release-chat",
        db=db,
        agents=[writer],
        registry=Registry(agents=[writer]),
        goals=GoalsConfig(model=model),
        manager=OSManager(model=model, access_docs=False),
        queue=QueueConfig(durable=True, db=db),
    )
    return agent_os.get_app()


if __name__ == "__main__":
    port = int(getenv("AGENT_OS_PORT", "7777"))
    uvicorn.run(app(), host="127.0.0.1", port=port)
