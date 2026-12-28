"""Start a local platform where Super Agent can set up a goal and schedule reviews."""

import uvicorn
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, CompanyConfig, OSManager
from fastapi import FastAPI


def app() -> FastAPI:
    platform = AgentOS(
        name="My Agent Platform",
        db=SqliteDb(db_file="company.db"),
        # Register the same model for Super Agent and Platform Builder.
        manager=OSManager(model=OpenAIResponses(id="gpt-6.1-terra"), access_docs=False),
        company=CompanyConfig(),
        scheduler=True,
        scheduler_base_url="http://127.0.0.1:7777",
        telemetry=False,
    )
    return platform.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
