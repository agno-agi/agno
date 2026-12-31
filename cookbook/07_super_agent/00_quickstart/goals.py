"""Ask Super Agent to create a Goal, then find it again in a new conversation."""

import uvicorn
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, OSManager
from fastapi import FastAPI


def app() -> FastAPI:
    agent_os = AgentOS(
        name="Documentation goals",
        db=SqliteDb(db_file="tmp/manager.db"),
        # Passing a model instance also registers it for Platform Builder.
        manager=OSManager(model=OpenAIResponses(id="gpt-6.1-terra"), access_docs=False),
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
