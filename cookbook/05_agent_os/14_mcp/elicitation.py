"""Ask an MCP client to confirm a simulated restart or supply a replica count."""

import os

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, MCPConfig
from agno.team import Team
from agno.tools import tool
from fastapi import FastAPI


@tool(requires_confirmation=True)
def restart_service(service: str) -> str:
    """Simulate a restart after confirmation."""
    return f"Simulated restart of {service}."


@tool(requires_user_input=True, user_input_fields=["replicas"])
def scale_service(service: str, replicas: int | None = None) -> str:
    """Ask the user how many replicas to simulate."""
    if replicas is None or replicas < 1:
        return "Skipped scaling. Choose a positive replica count."
    return f"Simulated scaling of {service} to {replicas} replicas."


def create_app() -> FastAPI:
    db = SqliteDb(id="mcp-elicitation-db", db_file="tmp/mcp_elicitation.db")
    instructions = """\
Call restart_service or scale_service once, as requested.
Let the tool ask for confirmation or the replica count.
Report the simulation result or refusal. Never retry a declined request."""

    operations = Agent(
        id="operations-agent",
        name="Operations Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[restart_service, scale_service],
        tool_call_limit=1,
        instructions=instructions,
    )
    operator = Agent(
        id="operator",
        name="Operator",
        role="Simulates service restarts and scaling.",
        model="openai:gpt-6.1-terra",
        tools=[restart_service, scale_service],
        tool_call_limit=1,
        instructions=instructions,
    )
    team = Team(
        id="operations-team",
        name="Operations Team",
        model="openai:gpt-6.1-terra",
        db=db,
        tool_call_limit=1,
        members=[operator],
        instructions="""\
Delegate each request to the Operator once, even when details are missing.
Let the Operator's tools ask the questions. Relay the result or refusal.""",
    )

    agent_os = AgentOS(
        telemetry=False,
        id="mcp-elicitation-os",
        db=db,
        agents=[operations],
        teams=[team],
        mcp=MCPConfig(default_tools=True, elicit_on_pause=True),
    )
    return agent_os.get_app()


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY to run this server.")
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
