"""Ask Super Agent to read goals.py and look up how to add knowledge."""

from pathlib import Path

import uvicorn
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, OSManager
from fastapi import FastAPI


def app() -> FastAPI:
    agent_os = AgentOS(
        name="Manager source and docs",
        db=SqliteDb(db_file="tmp/manager_source.db"),
        manager=OSManager(
            model="openai:gpt-6.1-terra",
            root=Path(__file__).resolve().parents[1] / "00_quickstart",
        ),
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
