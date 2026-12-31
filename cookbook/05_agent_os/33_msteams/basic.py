"""Serve a Teams assistant that remembers the last three turns in a chat."""

from os import getenv

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.os.interfaces.msteams import MSTeams

    if not getenv("MICROSOFT_APP_ID", "").strip():
        raise ValueError("Set MICROSOFT_APP_ID before starting the Teams server.")

    db = SqliteDb(
        id="msteams-basic-db",
        db_file="tmp/msteams_basic.db",
    )

    assistant = Agent(
        id="msteams-assistant",
        name="Teams Assistant",
        model="openai:gpt-6.1-terra",
        db=db,
        instructions="""\
You are chatting with the user on Microsoft Teams.
Keep responses short and easy to scan in a chat.
""",
        add_history_to_context=True,
        num_history_runs=3,
    )

    agent_os = AgentOS(
        id="msteams-basic-os",
        description="A minimal AgentOS exposed through the Microsoft Teams interface.",
        agents=[assistant],
        interfaces=[MSTeams(agent=assistant)],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
