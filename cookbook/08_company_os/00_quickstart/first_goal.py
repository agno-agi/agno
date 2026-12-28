"""Give AgentOS a standing responsibility for the documentation."""

from os import getenv

import uvicorn
from agno.db.sqlite import SqliteDb
from agno.goals import Goal
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    documentation = Goal(
        id="documentation",
        name="Documentation",
        objective="Keep the installation guide in sync with every release.",
    )

    agent_os = AgentOS(
        telemetry=False,
        db=SqliteDb(db_file="tmp/first_goal.db"),
        goals=[documentation],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(
        app, factory=True, host="127.0.0.1", port=int(getenv("AGENT_OS_PORT", "7777"))
    )
