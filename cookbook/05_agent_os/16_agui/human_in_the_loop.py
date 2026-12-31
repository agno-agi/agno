"""
Confirm a Backend Tool over AG-UI
=================================

Pause a simulated email with requires_confirmation, stream the
requirement to the frontend, and resume the persisted run after the user
accepts or rejects it.

Prerequisites: OPENAI_API_KEY
Run: .venvs/demo/bin/python cookbook/05_agent_os/16_agui/human_in_the_loop.py
Try: Request a simulated email to ops@example.com through http://localhost:7777/human-in-the-loop/agui
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools import tool
from fastapi import FastAPI


@tool(requires_confirmation=True)
def send_email(to: str, subject: str, body: str) -> str:
    """Simulate a confirmed email without contacting a mail service."""
    return f"Simulated email to {to} with subject '{subject}'."


def app() -> FastAPI:
    from agno.os.interfaces.agui import AGUI

    db = SqliteDb(
        id="agui-hitl-db",
        db_file="tmp/agui_hitl.db",
    )

    email_agent = Agent(
        id="agui-email-agent",
        name="AG-UI Email Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[send_email],
        instructions="""\
Use send_email to simulate an email when the user provides a recipient,
subject and body. Let the frontend ask for confirmation.
Wait for the tool result before describing the outcome.
Report the simulated recipient and subject or say the user declined.
""",
    )

    agent_os = AgentOS(
        id="agui-hitl-os",
        description="Backend tool confirmation and resume through AG-UI.",
        agents=[email_agent],
        interfaces=[AGUI(agent=email_agent, prefix="/human-in-the-loop")],
    )

    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
