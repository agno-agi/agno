"""
Coordinate a Compound Incident in Slack
=======================================

Combine user feedback, external execution, confirmation, and required user
input in one persisted incident run. tool_choice="required" keeps each turn
auditable. Use sample output instead of running a command. conclude_incident ends the drill.

Prerequisites: SLACK_TOKEN, SLACK_SIGNING_SECRET, OPENAI_API_KEY
Run: .venvs/demo/bin/python cookbook/05_agent_os/17_slack/hitl_incident_commander.py
Try in Slack: Ask "Simulate triage for api-gateway returning 500s in eu-west."
Slack scopes: app_mentions:read, assistant:write, chat:write, im:history
"""

from dataclasses import dataclass
from typing import Literal
from uuid import uuid4

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools import tool
from agno.tools.user_feedback import UserFeedbackTools
from fastapi import FastAPI


@dataclass
class Service:
    region: str
    replicas: int
    runbook: str


services = {
    "api-gateway": Service("eu-west", 12, "rb/api-gateway"),
    "order-worker": Service("eu-west", 6, "rb/order-worker"),
    "user-profile": Service("us-east", 4, "rb/user-profile"),
}
incidents: list[dict[str, str]] = []


@tool
def lookup_service(service_name: str) -> str:
    """Return deployment context for a production service."""
    service = services.get(service_name)
    if service is None:
        return (
            f"No service named {service_name}. Known services: {', '.join(services)}."
        )
    return (
        f"{service_name}: region={service.region}, replicas={service.replicas}, "
        f"runbook={service.runbook}"
    )


@tool(external_execution=True)
def run_diagnostic(command: Literal["kubectl get pods -n demo"], note: str = "") -> str:
    """Collect a simulated diagnostic result from the operator in Slack."""
    return f"{command}\nContext: {note}".strip()


@tool(requires_confirmation=True)
def restart_service(service_name: str, reason: str) -> str:
    """Simulate restarting the service after the operator approves."""
    service = services.get(service_name)
    if service is None:
        return f"No service named {service_name}; nothing restarted."
    return (
        f"Simulated restart of {service.replicas} replicas of {service_name} "
        f"in {service.region}. Reason: {reason}"
    )


@tool(requires_user_input=True, user_input_fields=["priority", "on_call_owner"])
def file_incident_retro(
    title: str,
    summary: str,
    priority: Literal["P0", "P1", "P2", "P3"],
    on_call_owner: str,
) -> str:
    """File the retrospective after Slack collects priority and ownership."""
    incident_id = f"INC-{uuid4().hex[:6].upper()}"
    incidents.append(
        {
            "id": incident_id,
            "title": title,
            "priority": priority,
            "owner": on_call_owner,
        }
    )
    return (
        f"Filed {incident_id}: {title} "
        f"(priority={priority}, owner={on_call_owner}). Summary: {summary}"
    )


@tool(stop_after_tool_call=True)
def conclude_incident(summary: str) -> str:
    """End the required-tool run with a final operator-facing summary."""
    return summary


def app() -> FastAPI:
    from agno.os.interfaces.slack import Slack
    from agno.tools.websearch import WebSearchTools

    db = SqliteDb(
        id="slack-hitl-incident-db",
        db_file="tmp/slack_hitl_incident.db",
    )

    incident_commander = Agent(
        id="slack-incident-commander",
        name="Slack Incident Commander",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[
            UserFeedbackTools(),
            lookup_service,
            run_diagnostic,
            restart_service,
            file_incident_retro,
            conclude_incident,
            WebSearchTools(),
        ],
        instructions="""\
Run an incident drill. Use one tool at a time.
Ask for severity and affected systems with ask_user.
Look up the affected service with lookup_service.
Call run_diagnostic with kubectl get pods -n demo and ask for simulated output.
Use web search only for public error names missing from the runbook.
If the evidence supports a restart, propose restart_service. Respect a denial.
Call file_incident_retro and leave priority and owner to the Slack form.
Finish with conclude_incident. Identify all actions as simulated.
""",
        tool_choice="required",
    )

    agent_os = AgentOS(
        id="slack-hitl-incident-os",
        description="AgentOS rendering all four run pause types through Slack.",
        db=db,
        agents=[incident_commander],
        interfaces=[Slack(agent=incident_commander)],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
