"""Pause a simulated data deletion until a reviewer decides."""

import uvicorn
from agno.agent import Agent
from agno.approval import approval
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools import tool
from fastapi import FastAPI


@approval(type="required")
@tool(requires_confirmation=True)
def delete_user_data(user_id: str) -> str:
    """Simulate a deletion for a test account without changing any data."""
    return f"Simulation complete for user {user_id}. No data was deleted."


def app() -> FastAPI:
    db = SqliteDb(db_file="tmp/approvals.db")
    agent = Agent(
        id="data-manager",
        model="openai:gpt-6.1-terra",
        tools=[delete_user_data],
        instructions="""Call delete_user_data only for an explicit request with a test user ID.
Report the review outcome and never retry a rejected request.""",
        db=db,
    )
    return AgentOS(agents=[agent], db=db).get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
