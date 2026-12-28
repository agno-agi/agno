"""Serve a local assistant that answers questions about three sample files."""

from pathlib import Path

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools.workspace import Workspace
from fastapi import FastAPI


def create_app() -> FastAPI:
    folder = Path(__file__).resolve().parent / "data"
    db = SqliteDb(db_file="tmp/workbench.db")
    workbench = Agent(
        name="Workbench",
        model="openai:gpt-6.1-terra",
        tools=[Workspace(root=folder, allowed=["list", "read", "search"])],
        instructions="""\
Read the relevant files before answering.
Cite each filename and show your calculation when adding expenses.
""",
        db=db,
        enable_agentic_memory=True,
        add_history_to_context=True,
        num_history_runs=3,
    )
    return AgentOS(agents=[workbench], db=db, tracing=True).get_app()


if __name__ == "__main__":
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
