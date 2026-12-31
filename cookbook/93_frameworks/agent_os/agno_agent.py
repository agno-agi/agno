"""Ask a native Agno agent to review the sample shipping policy."""

import uvicorn
from _reviewers import agno_reviewer
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def create_app() -> FastAPI:
    return AgentOS(
        agents=[agno_reviewer()],
        tracing=True,
        db=SqliteDb(db_file="tmp/agno_agent.db"),
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
