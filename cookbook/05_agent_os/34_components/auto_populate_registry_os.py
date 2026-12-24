"""Serve a team and find its discovered tools at http://localhost:7777/registry?resource_type=tool."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.team import Team


def get_weather(city: str) -> str:
    """Return the weather for a city."""
    return f"Sample forecast for {city} is sunny."


db = SqliteDb(db_file="tmp/auto_registry_os.db", id="auto-registry-os-db")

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

agent_os = AgentOS(
    id="auto-registry-os",
    teams=[content_team],
    db=db,
)

app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app)
