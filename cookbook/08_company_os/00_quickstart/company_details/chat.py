"""Tell Super Agent what your company does and ask again in a new chat."""

from os import getenv

import uvicorn
from agno.db.sqlite import SqliteDb
from agno.goals import GoalsConfig
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, OSManager
from fastapi import FastAPI


def app() -> FastAPI:
    model = OpenAIResponses(id="gpt-6.1-terra")
    agent_os = AgentOS(
        telemetry=False,
        db=SqliteDb(db_file="tmp/company-details.db"),
        goals=GoalsConfig(name="Example company", model=model),
        manager=OSManager(model=model, access_docs=False),
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(
        app, factory=True, host="127.0.0.1", port=int(getenv("AGENT_OS_PORT", "7777"))
    )
