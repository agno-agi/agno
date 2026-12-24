"""Share project notes while keeping personal preferences separate."""

import uvicorn
from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem
from agno.learn import (
    LearningMachine,
    LearningMode,
    UserMemoryConfig,
    UserProfileConfig,
)
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, OSManager
from agno.registry import Registry
from fastapi import FastAPI


def app() -> FastAPI:
    db = SqliteDb(db_file="tmp/manager_resources.db")
    model = OpenAIResponses(id="gpt-6.1-terra")

    # One notebook for everyone who uses this AgentOS, including when user isolation is on.
    notes = FileSystem(db, namespace="shared-notes", user_scoped=False)

    # The manager remembers each user separately.
    memory = LearningMachine(
        name="manager-memory",
        db=db,
        model=model,
        user_profile=UserProfileConfig(mode=LearningMode.AGENTIC),
        user_memory=UserMemoryConfig(mode=LearningMode.AGENTIC),
    )

    agent_os = AgentOS(
        name="Manager with resources",
        db=db,
        # An agent Super Agent builds can be given the same notebook.
        registry=Registry(tools=[notes.tools(name="notes", add_instructions=True)]),
        manager=OSManager(model=model, access_docs=False, notes=notes, learning=memory),
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
