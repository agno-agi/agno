"""Inspect a tool call checkpoint and continue the run from that boundary."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def get_population(city: str) -> str:
    """Return a sample population for Paris, Tokyo or Lagos."""
    data = {"Paris": "2.1M", "Tokyo": "13.9M", "Lagos": "15.3M"}
    return data.get(city, "unknown")


def app() -> FastAPI:
    db = SqliteDb(db_file="tmp/agent_checkpoint_endpoints.db")
    agent = Agent(
        id="travel-agent",
        name="Travel Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[get_population],
        checkpoint="tool-batch",
        instructions="""\
Use get_population for each requested city.
Report only the sample figures returned by the tool.
""",
    )
    agent_os = AgentOS(db=db, agents=[agent])
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
