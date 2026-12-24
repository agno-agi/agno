"""Read the same user preferences through an agent and the learnings API."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import LearningMachine
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    db = SqliteDb(
        id="learnings-db",
        db_file="tmp/learnings.db",
    )

    learning = LearningMachine(
        db=db,
        model=OpenAIResponses(id="gpt-6.1-terra"),
        user_profile=True,
        user_memory=True,
        namespace="global",
    )

    learning_assistant = Agent(
        id="learning-assistant",
        name="Learning Assistant",
        model="openai:gpt-6.1-terra",
        db=db,
        learning=learning,
        instructions="""\
    Use saved preferences when they are relevant.
    Keep your answer short and tell the user what you understood.
    """,
    )

    agent_os = AgentOS(
        id="learnings-os",
        telemetry=False,
        description="AgentOS exposing agent learning and learning CRUD routes.",
        db=db,
        agents=[learning_assistant],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
