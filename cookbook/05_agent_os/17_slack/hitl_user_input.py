"""
Collect Structured User Input in Slack
======================================

Draft a support ticket from the conversation, then pause with a Slack form so
the requester supplies the priority and owning component.

Prerequisites: SLACK_TOKEN, SLACK_SIGNING_SECRET, OPENAI_API_KEY
Run: .venvs/demo/bin/python cookbook/05_agent_os/17_slack/hitl_user_input.py
Try in Slack: Ask "Open a ticket for a profile photo that never finishes uploading."
Slack scopes: app_mentions:read, assistant:write, chat:write, im:history
"""

from typing import Literal
from uuid import uuid4

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools import tool
from fastapi import FastAPI

tickets = [
    {
        "id": "SUP-A1B2C3",
        "title": "Checkout 500 when cart is empty",
        "status": "open",
    }
]


@tool
def search_existing_tickets(query: str) -> list[dict[str, str]]:
    """Return open tickets whose title contains the query."""
    normalized = query.lower()
    return [
        ticket
        for ticket in tickets
        if normalized in ticket["title"].lower() and ticket["status"] == "open"
    ]


@tool(requires_user_input=True, user_input_fields=["priority", "component"])
def create_support_ticket(
    title: str,
    description: str,
    priority: Literal["P0", "P1", "P2", "P3"],
    component: str,
) -> str:
    """Create a support ticket after Slack collects its routing fields."""
    ticket_id = f"SUP-{uuid4().hex[:6].upper()}"
    tickets.append({"id": ticket_id, "title": title, "status": "open"})
    return (
        f"Opened {ticket_id}: {title} "
        f"(priority={priority}, component={component}). Description: {description}"
    )


def app() -> FastAPI:
    from agno.os.interfaces.slack import Slack

    db = SqliteDb(
        id="slack-hitl-user-input-db",
        db_file="tmp/slack_hitl_user_input.db",
    )

    support_agent = Agent(
        id="slack-support-intake-agent",
        name="Slack Support Intake",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[search_existing_tickets, create_support_ticket],
        instructions="""\
Search for a duplicate before filing a ticket.
If a ticket matches, return its ID and stop.
Otherwise call create_support_ticket with a concise title and description.
Let the requester choose the priority and component in the Slack form.
""",
    )

    agent_os = AgentOS(
        id="slack-hitl-user-input-os",
        description="AgentOS collecting required tool fields through a Slack form.",
        db=db,
        agents=[support_agent],
        interfaces=[Slack(agent=support_agent)],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
