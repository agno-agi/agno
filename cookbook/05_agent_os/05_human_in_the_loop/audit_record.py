"""Read the audit record for a simulated key rotation after an operator decision."""

import argparse
import json
import os
from uuid import uuid4

import httpx
import uvicorn
from agno.agent import Agent
from agno.approval import approval
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools import tool
from fastapi import FastAPI

BASE_URL = os.getenv("AGENT_OS_BASE_URL", "http://127.0.0.1:7777")
AGENT_ID = "audit-record-agent"


@approval(type="audit")
@tool(requires_confirmation=True)
def rotate_api_key(service: str) -> str:
    """Simulate a service key rotation. No credentials are changed."""
    return f"Simulated key rotation for {service}"


def app() -> FastAPI:
    db = SqliteDb(
        id="audit-record-db",
        db_file="tmp/agent_os_audit_approval.db",
        approvals_table="approvals",
    )
    agent = Agent(
        id=AGENT_ID,
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[rotate_api_key],
        instructions="""Call rotate_api_key once with the requested service name.
After the operator's decision, report the outcome without retrying.""",
    )
    return AgentOS(id="audit-record-os", db=db, agents=[agent]).get_app()


def review_rotation(client: httpx.Client, approve: bool) -> None:
    runs = f"/agents/{AGENT_ID}/runs"
    response = client.post(
        runs,
        data={
            "message": "Simulate rotating the API key for the service named search.",
            "session_id": str(uuid4()),
            "stream": "false",
        },
    )
    response.raise_for_status()
    run = response.json()
    tools = run.get("tools") or []
    if run["status"] != "PAUSED" or len(tools) != 1:
        raise RuntimeError("The agent did not pause for a single tool call.")

    request = tools[0]
    if (
        request.get("tool_name") != "rotate_api_key"
        or request.get("tool_args") != {"service": "search"}
        or not request.get("requires_confirmation")
    ):
        raise RuntimeError("Only the simulated search key rotation can be reviewed.")

    request["confirmed"] = approve
    response = client.post(
        f"{runs}/{run['run_id']}/continue",
        data={
            "tools": json.dumps(tools),
            "session_id": run["session_id"],
            "stream": "false",
        },
    )
    response.raise_for_status()
    result = response.json()
    if result["status"] != "COMPLETED":
        raise RuntimeError(f"Agent stopped: {result['status']}")
    print(result["content"])

    response = client.get(
        "/approvals", params={"run_id": run["run_id"], "approval_type": "audit"}
    )
    response.raise_for_status()
    records = response.json()["data"]
    if not records:
        raise RuntimeError("No audit record was saved for this decision.")
    for record in records:
        print(f"Audit record: {record['id']} ({record['status']})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--demo", action="store_true", help="Decline the simulated rotation by default."
    )
    parser.add_argument(
        "--approve", action="store_true", help="Approve the simulated rotation instead."
    )
    args = parser.parse_args()
    if args.demo or args.approve:
        with httpx.Client(base_url=BASE_URL, timeout=120) as client:
            review_rotation(client, args.approve)
    else:
        uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
