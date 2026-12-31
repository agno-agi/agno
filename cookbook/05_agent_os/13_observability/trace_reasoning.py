"""Inspect the reasoning tool calls a capacity planner makes during a run."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools.reasoning import ReasoningTools
from fastapi import FastAPI


def app() -> FastAPI:
    db = SqliteDb(id="capacity", db_file="tmp/capacity.db")
    planner = Agent(
        id="capacity-planner",
        name="Capacity Planner",
        model="openai:gpt-6.1-terra",
        tools=[ReasoningTools(add_instructions=True)],
        instructions="""\
Use the reasoning tools to compare the requested throughput with worker capacity.
Report the minimum number of workers and state your assumptions.
""",
        stream_events=True,
        db=db,
    )
    return AgentOS(agents=[planner], db=db, tracing=True).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
