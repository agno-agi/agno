"""Inspect models, tools and databases discovered from a team and a workflow."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.team import Team
from agno.workflow import Step, Workflow


def get_weather(city: str) -> str:
    """Return the weather for a city."""
    return f"Sample forecast for {city} is sunny."


db = SqliteDb(db_file="tmp/auto_registry.db", id="auto-registry-db")

researcher = Agent(
    id="researcher",
    name="Researcher",
    model="openai:gpt-6.1-terra",
    tools=[get_weather],
    db=db,
)

writer = Agent(
    id="writer",
    name="Writer",
    model="openai:gpt-5.6-luna",
)

content_team = Team(
    id="content-team",
    name="Content Team",
    model="openai:gpt-6.1-terra",
    members=[researcher, writer],
)

summarizer = Agent(
    id="summarizer",
    name="Summarizer",
    model="openai:gpt-6.1-terra",
)

content_workflow = Workflow(
    id="content-workflow",
    name="Content Workflow",
    steps=[Step(name="Summarize", agent=summarizer)],
)

agent_os = AgentOS(
    id="auto-registry-os",
    teams=[content_team],
    workflows=[content_workflow],
)

if __name__ == "__main__":
    registry = agent_os.registry

    print("Models discovered:")
    for model in registry.models:
        print(f"  - {model.provider}:{model.id}")

    print("\nTools discovered:")
    for tool in registry.tools:
        name = getattr(tool, "name", None) or getattr(tool, "__name__", None)
        print(f"  - {name}")

    print("\nDatabases discovered:")
    for database in registry.dbs:
        print(f"  - {database.id}")
