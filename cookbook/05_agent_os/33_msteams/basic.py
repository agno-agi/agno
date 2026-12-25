"""
Serve an Agent on Microsoft Teams
=================================

Mount one Agent on AgentOS's Microsoft Teams interface. The interface verifies
the inbound Bot Framework token, keeps one session per personal chat, group
chat, or channel thread (`/new` starts a fresh one in a personal chat), and
posts the Agent's response back to the chat.

Prerequisites: OPENAI_API_KEY and the MICROSOFT_APP_* credentials in README.md
Run: .venvs/demo/bin/python cookbook/05_agent_os/33_msteams/basic.py
Try in Teams: Mention a project name and ask for it again, or summarize a sample PDF.
Teams manifest: set `supportsFiles: true` for file uploads
"""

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
