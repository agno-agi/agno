"""Ask Super Agent to read basic.py and look up how to add knowledge."""

from pathlib import Path

import uvicorn
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, OSManager
from fastapi import FastAPI


def app() -> FastAPI:
    agent_os = AgentOS(
        name="Manager source and docs",
        db=SqliteDb(db_file="tmp/manager_source.db"),
        manager=OSManager(
            model=OpenAIResponses(id="gpt-6.1-terra"),
            root=Path(__file__).parent,
        ),
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
