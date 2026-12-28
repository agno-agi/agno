"""Approve or deny a simulated email delivery in a Slack test workspace."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools import tool
from fastapi import FastAPI


@tool(requires_confirmation=True)
def send_email(to: str, subject: str, body: str) -> str:
    """Simulate sending an email to the specified recipient."""
    return f"Simulation complete. No email was sent to {to}."


def app() -> FastAPI:
    from agno.os.interfaces.slack import Slack

    db = SqliteDb(db_file="tmp/slack_approval.db")
    agent = Agent(
        id="email-assistant",
        name="Email Assistant",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[send_email],
        instructions="""\
Use send_email for simulated email requests and report the tool result.
If the user denies the request, stop without retrying.
""",
    )
    return AgentOS(agents=[agent], db=db, interfaces=[Slack(agent=agent)]).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
