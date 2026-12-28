"""Queue a request whose writing style can be reconstructed on the worker."""

from os import getenv
from typing import Literal, cast

from agno.agent import Agent, AgentFactory
from agno.db.postgres import PostgresDb
from agno.factory import RequestContext
from agno.os import AgentOS, QueueConfig
from pydantic import BaseModel

db = PostgresDb(
    id="durable-factory-db",
    db_url=getenv(
        "FACTORY_DEMO_DATABASE_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"
    ),
)


class WriterInput(BaseModel):
    """Client-controlled configuration, validated at the door and on the worker."""

    style: Literal["haiku", "limerick"] = "haiku"


def build_writer(ctx: RequestContext) -> Agent:
    """Build the Agent from the context's data fields only."""
    config = cast(WriterInput, ctx.input)
    return Agent(
        model="openai:gpt-6.1-terra",
        instructions=f"Reply with a single {config.style} and nothing else.",
    )


writer_factory = AgentFactory(
    id="durable-writer",
    name="Durable Writer",
    description="Builds a writer from validated factory_input.",
    db=db,
    factory=build_writer,
    input_schema=WriterInput,
)

agent_os = AgentOS(
    id="durable-factory-os",
    description="AgentOS queueing factory-built runs on the durable job queue.",
    agents=[writer_factory],
    db=db,
    queue=QueueConfig(durable=True),
)
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1")
