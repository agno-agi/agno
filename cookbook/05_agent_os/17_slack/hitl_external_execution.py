"""
Return External Tool Execution to Slack
=======================================

Pause on a Kubernetes diagnostic the Agent cannot execute. Slack displays the
tool name and command argument, then collects the operator's external result.

Prerequisites: SLACK_TOKEN, SLACK_SIGNING_SECRET, OPENAI_API_KEY
Run: .venvs/demo/bin/python cookbook/05_agent_os/17_slack/hitl_external_execution.py
Try in Slack: Ask "Check the demo pods." Submit "api-gateway Running, worker Pending" as sample output.
Slack scopes: app_mentions:read, assistant:write, chat:write, im:history
"""

from typing import Literal

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools import tool
from fastapi import FastAPI

runbooks = {
    "CrashLoopBackOff": "Inspect lastState, then check previous logs and memory limits.",
    "ImagePullBackOff": "Verify the image tag and the ServiceAccount imagePullSecrets.",
    "Pending": "Inspect scheduling events, requested resources, and node selectors.",
}


@tool(external_execution=True)
def run_kubectl(command: Literal["kubectl get pods -n demo"]) -> str:
    """Collect simulated pod status from the operator in Slack."""
    return command


@tool
def lookup_runbook(symptom: str) -> str:
    """Return internal remediation guidance for a Kubernetes pod symptom."""
    return runbooks.get(symptom, f"No internal runbook found for {symptom}.")


def app() -> FastAPI:
    from agno.os.interfaces.slack import Slack
    from agno.tools.websearch import WebSearchTools

    db = SqliteDb(
        id="slack-hitl-external-db",
        db_file="tmp/slack_hitl_external.db",
    )

    devops_agent = Agent(
        id="slack-devops-agent",
        name="Slack DevOps Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[run_kubectl, lookup_runbook, WebSearchTools()],
        instructions="""\
For pod health, call run_kubectl with the sample command kubectl get pods -n demo.
Ask for simulated output only. Never ask someone to run a command.
Analyze the submitted output and count healthy and unhealthy pods.
Try lookup_runbook first. Search only for public error names when needed.
""",
    )

    agent_os = AgentOS(
        id="slack-hitl-external-os",
        description="AgentOS resuming an externally executed tool through Slack.",
        db=db,
        agents=[devops_agent],
        interfaces=[Slack(agent=devops_agent)],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
