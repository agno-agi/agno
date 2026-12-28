"""Let the caller choose a research perspective and one to five points."""

from typing import Literal, cast

from agno.agent import Agent, AgentFactory
from agno.db.sqlite import SqliteDb
from agno.factory import RequestContext
from agno.os import AgentOS
from pydantic import BaseModel, Field


class ResearchInput(BaseModel):
    persona: Literal["analyst", "advisor", "skeptic"] = "analyst"
    depth: int = Field(default=2, ge=1, le=5)


def build_research_agent(ctx: RequestContext) -> Agent:
    """AgentOS validates the input before calling the factory."""
    config = cast(ResearchInput, ctx.input)
    return Agent(
        model="openai:gpt-6.1-terra",
        instructions=f"""\
Answer as a {config.persona}.
Give exactly {config.depth} numbered points.
Start with the first point.
""",
    )


research_factory = AgentFactory(
    id="research-assistant",
    name="Configurable Research Assistant",
    db=SqliteDb(
        id="input-schema-factory-db", db_file="tmp/21_factories_input_schema.db"
    ),
    factory=build_research_agent,
    input_schema=ResearchInput,
)

agent_os = AgentOS(id="input-schema-factory-os", agents=[research_factory])
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1")
